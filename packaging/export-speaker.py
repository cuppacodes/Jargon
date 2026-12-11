# /// script
# requires-python = "==3.13.*"
# dependencies = ["pocket-tts==4.0.1", "onnx==1.23.2", "onnxruntime==1.32.0"]
# ///
"""Export Kyutai's Pocket TTS (English, October 2026) to ONNX for Jargon's read-aloud.

    uv run packaging/export-speaker.py [OUT]      (OUT defaults to dist/speaker)

Writes:
  tokenizer.json    Kyutai's tokenizer
  text.npy          the text lookup table
  step.onnx         one step of the language model: it reads a voice or text prompt, or
                    makes the next frame of speech from random noise, and says when to stop
  decoder.onnx      Mimi's decoder: frames to 24 kHz audio, a piece at a time
  state.json        the memory each model carries between calls, to start it empty
  voices/*.npy      the two Newcastle voices, if you have access to kyutai/pocket-tts
                    (they are made from VCTK recordings with Kyutai's voice copying)

Both models carry their memory as inputs and outputs (the original keeps it in PyTorch
objects); everything else is Kyutai's code. It then checks the export against Kyutai's own
generation, with the same random numbers, and quantises the language model to int8.
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from pocket_tts import TTSModel
from pocket_tts.data.audio import audio_read
from pocket_tts.data.audio_utils import convert_audio, end_on_pause
from pocket_tts.modules.attention import StreamingMultiheadAttention
from pocket_tts.modules.conv import StreamingConv1d, StreamingConvTranspose1d
from pocket_tts.modules.stateful_module import StatefulModule
from pocket_tts.utils.utils import download_if_necessary

VOICES = {  # VCTK speakers (CC BY 4.0), the recordings Kyutai keeps in kyutai/tts-voices
    "p286": "hf://kyutai/tts-voices/vctk/p286_023_enhanced.wav",
    "p269": "hf://kyutai/tts-voices/vctk/p269_023_enhanced.wav",
}
TEMPERATURE = 0.3  # Kyutai's default for this model


# Memory as plain tensors. Each stateful module's state is a dict; these forwards replace
# the original ones (which write into preallocated buffers) with ones that return new
# tensors, so the state can be a model input and output.


def attention(self, query, model_state, attn_mask=None):
    state = self.get_state(model_state)
    b, t, _ = query.shape
    d = self.dim_per_head
    projected = self.in_proj(query)
    q = projected[..., : self.attn_dim].view(b, t, self.num_heads, d)
    k, v = projected[..., self.attn_dim :].view(b, t, 2, self.num_kv_heads, d).unbind(2)
    offset = state["offset"]
    q, k = self.rope(q, k, offset=offset)
    past = state["k"].shape[2]
    keys = torch.cat([state["k"], k.transpose(1, 2)], dim=2)
    values = torch.cat([state["v"], v.transpose(1, 2)], dim=2)
    delta = (offset + torch.arange(t))[:, None] - (offset - past + torch.arange(keys.shape[2]))
    mask = delta >= 0
    if self.context is not None:
        mask = mask & (delta < self.context)
    repeat = self.num_heads // self.num_kv_heads
    x = torch.nn.functional.scaled_dot_product_attention(
        q.transpose(1, 2),
        keys.repeat_interleave(repeat, dim=1),
        values.repeat_interleave(repeat, dim=1),
        mask,
    )
    if self.context is not None:  # only the last `context` positions are ever looked at
        keys, values = keys[:, :, -self.context :], values[:, :, -self.context :]
    state.update(k=keys, v=values, offset=offset + t)
    return self.out_proj(x.transpose(1, 2).reshape(b, t, self.num_heads * d))


def conv(self, x, model_state):
    state = self.get_state(model_state)
    if "previous" in state:
        kept = state["previous"].shape[-1]
        x = torch.cat([state["previous"], x], dim=-1)
        state["previous"] = x[..., -kept:]
    return self.conv(x)


def conv_transpose(self, x, model_state):
    state = self.get_state(model_state)
    y = self.convtr(x)
    if "partial" in state:
        kept = state["partial"].shape[-1]
        y = torch.cat([y[..., :kept] + state["partial"], y[..., kept:]], dim=-1)
        tail = y[..., -kept:]
        state["partial"] = tail if self.convtr.bias is None else tail - self.convtr.bias[:, None]
        y = y[..., :-kept]
    return y


def empty_state(module: StatefulModule) -> dict[str, torch.Tensor]:
    if isinstance(module, StreamingMultiheadAttention):
        cache = torch.zeros(1, module.num_kv_heads, 0, module.dim_per_head)
        return {"k": cache, "v": cache.clone(), "offset": torch.tensor(0)}
    if isinstance(module, StreamingConv1d):
        assert module.pad_mode == "constant"
        kept = module._effective_kernel_size - module._stride
        return {"previous": torch.zeros(1, module.conv.in_channels, kept)} if kept else {}
    if isinstance(module, StreamingConvTranspose1d):
        kept = module._kernel_size - module._stride
        return {"partial": torch.zeros(1, module.convtr.out_channels, kept)} if kept else {}
    raise TypeError(type(module))


class Memory:
    """The stateful modules under `root` (those named with one of `prefixes`), flattened."""

    def __init__(self, root: torch.nn.Module, prefixes: tuple[str, ...] = ("",)):
        self.modules = {
            m._module_absolute_name: m
            for name, m in root.named_modules()
            if isinstance(m, StatefulModule) and name.startswith(prefixes)
        }
        self.keys = [(n, k) for n, m in self.modules.items() for k in sorted(empty_state(m))]

    def empty(self) -> list[torch.Tensor]:
        states = {n: empty_state(m) for n, m in self.modules.items()}
        return [states[n][k] for n, k in self.keys]

    def unflatten(self, tensors) -> dict:
        state = {n: {} for n in self.modules}
        for (n, k), tensor in zip(self.keys, tensors, strict=True):
            state[n][k] = tensor
        return state

    def flatten(self, state: dict) -> list[torch.Tensor]:
        return [state[n][k] for n, k in self.keys]

    def manifest(self) -> list[dict]:
        return [
            {"shape": list(t.shape), "dtype": str(t.dtype).removeprefix("torch.")}
            for t in self.empty()
        ]


class Step(torch.nn.Module):
    """One call of the language model: prompt with `conditioning` (voice or text), or give
    the last frame (NaN at the start) and noise to get the next frame and the stop score."""

    def __init__(self, model: TTSModel):
        super().__init__()
        self.lm = model.flow_lm
        assert self.lm.flow_type == "lsd" and model.sampler_decode_steps == 1
        self.memory = Memory(self.lm)

    def forward(self, latent, conditioning, noise, *state):
        lm, memory = self.lm, self.memory.unflatten(state)
        latent = torch.where(torch.isnan(latent), lm.bos_emb, latent)
        x = torch.cat([conditioning, lm.input_linear(latent)], dim=1)
        x = lm.out_norm(lm.transformer(x, memory))[:, -1]
        if lm.z_proj is not None:
            x = lm.z_proj(x)
        start, end = torch.zeros_like(noise[:, :1]), torch.ones_like(noise[:, :1])
        frame = noise + lm.flow_net(x, start, end, noise)
        return frame[:, None], lm.out_eos(x), *self.memory.flatten(memory)


class Decoder(torch.nn.Module):
    def __init__(self, model: TTSModel):
        super().__init__()
        self.mimi, self.lm = model.mimi, model.flow_lm
        self.memory = Memory(self.mimi, ("upsample", "decoder_transformer", "decoder."))

    def forward(self, latent, *state):
        memory = self.memory.unflatten(state)
        latent = latent * self.lm.emb_std + self.lm.emb_mean
        audio = self.mimi.decode_from_latent(latent, memory)
        return audio, *self.memory.flatten(memory)


def export(module, path: Path, inputs: dict, outputs: list[str], dynamic: dict) -> None:
    state = [f"state{i}" for i in range(len(module.memory.keys))]
    example = [t.clone() for t in module.memory.empty()]
    for i, (_, key) in enumerate(module.memory.keys):  # give caches a length to trace with
        if key in ("k", "v"):
            example[i] = torch.randn(*example[i].shape[:2], 3, example[i].shape[3])
            dynamic[state[i]] = {2: "past"}
            dynamic["new_" + state[i]] = {2: "next"}
        elif key == "offset":
            example[i] = torch.tensor(3)
    torch.onnx.export(
        module,
        (*inputs.values(), *example),
        str(path),
        input_names=[*inputs, *state],
        output_names=[*outputs, *("new_" + s for s in state)],
        dynamic_axes=dynamic,
        opset_version=17,
        dynamo=False,
    )


def voice_prompt(model: TTSModel, source: str) -> np.ndarray:
    """What the model hears of a recording: BOS, then the projected Mimi latents."""
    audio, rate = audio_read(download_if_necessary(source))
    audio = convert_audio(audio, rate, model.config.mimi.sample_rate, 1)
    audio = end_on_pause(audio, model.config.mimi.sample_rate)
    prompt = model._encode_audio(audio.unsqueeze(0))
    return torch.cat([model.flow_lm.bos_before_voice, prompt], dim=1).numpy()


CHECK_TEXT = "Hello there, this is a check that the export reads the same."


def same_noise(rows: np.ndarray):
    """Make Kyutai's sampler draw these rows, in order (it draws one per model call)."""
    drawn = iter(rows)
    torch.nn.init.normal_ = lambda t, **_: t.copy_(torch.from_numpy(next(drawn)))


def reference(model: TTSModel, noise: np.ndarray) -> np.ndarray:
    """Kyutai's own generation of CHECK_TEXT in the first voice, with `noise`."""
    normal = torch.nn.init.normal_
    same_noise(noise)
    try:
        state = model.get_state_for_audio_prompt(download_if_necessary(next(iter(VOICES.values()))))
        return model.generate_audio(state, CHECK_TEXT).numpy()
    finally:
        torch.nn.init.normal_ = normal


def generate(model: TTSModel, out: Path, suffix: str, prompt: np.ndarray, noise: np.ndarray):
    """The same generation with the exported models, as Jargon runs them."""
    import onnxruntime as ort
    from pocket_tts.models.text_chunking import prepare_text_prompt

    manifest = json.loads((out / "state.json").read_text())
    table = np.load(out / "text.npy")

    def empty(name):
        return [np.zeros(e["shape"], e["dtype"]) for e in manifest[name]]

    step = ort.InferenceSession(str(out / f"step{suffix}.onnx"))
    step_names = [i.name for i in step.get_inputs()]
    draws, state = iter(noise), empty("step")

    def call(latent, conditioning):
        nonlocal state
        values = [latent, conditioning, next(draws), *state]
        result = step.run(None, dict(zip(step_names, values, strict=True)))
        state = result[2:]
        return result[0], float(result[1][0, 0])

    nothing = np.zeros((1, 0, 32), np.float32)
    call(nothing, prompt)
    text, after = prepare_text_prompt(
        CHECK_TEXT,
        model.pad_with_spaces_for_short_inputs,
        model.remove_semicolons,
        replace_characters=model.replace_characters,
    )
    tokens = model.flow_lm.conditioner.tokenizer.encode(text)
    call(nothing, table[tokens][None])
    latent, frames, ended = np.full((1, 1, 32), np.nan, np.float32), [], None
    for i in range(model._estimate_max_gen_len(len(tokens))):
        frame, end = call(latent, np.zeros((1, 0, 1024), np.float32))
        if ended is None and end > model.eos_threshold and i >= model._MIN_FRAMES_BEFORE_EOS:
            ended = i
        if ended is not None and i >= ended + after + 2:
            break
        frames.append(frame)
        latent = frame
    decoder = ort.InferenceSession(str(out / "decoder.onnx"))
    names = [i.name for i in decoder.get_inputs()]
    audio = decoder.run(
        None, dict(zip(names, [np.concatenate(frames, 1), *empty("decoder")], strict=True))
    )[0]
    audio = audio.reshape(-1)
    audio[:120] *= np.linspace(0, 1, 120)  # Kyutai fades in each piece over 5 ms
    return audio


def compare(name: str, ours: np.ndarray, theirs: np.ndarray) -> None:
    n = min(len(ours), len(theirs))
    gap = np.abs(ours[:n] - theirs[:n]).max()
    print(f"{name}: {len(ours)} samples against {len(theirs)}, largest difference {gap:.5f}")


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/speaker")
    (out / "voices").mkdir(parents=True, exist_ok=True)
    model = TTSModel.load_model(language="english")
    noise = np.random.default_rng(0).normal(0, TEMPERATURE**0.5, (400, 1, 32)).astype(np.float32)
    theirs = reference(model, noise) if model.has_voice_cloning else None
    if theirs is not None:
        with torch.no_grad():
            for name, source in VOICES.items():
                np.save(out / "voices" / f"{name}.npy", voice_prompt(model, source))
    StreamingMultiheadAttention.forward = attention
    StreamingConv1d.forward = conv
    StreamingConvTranspose1d.forward = conv_transpose

    lm = model.flow_lm
    tokenizer = lm.conditioner.tokenizer
    (out / "tokenizer.json").write_text(tokenizer.tokenizer.to_str())
    np.save(out / "text.npy", lm.conditioner.embed.weight.detach().numpy())

    step, decoder = Step(model).eval(), Decoder(model).eval()
    with torch.no_grad():
        export(
            step,
            out / "step.onnx",
            {
                "latent": torch.randn(1, 1, lm.ldim),
                "conditioning": torch.randn(1, 2, lm.dim),
                "noise": torch.randn(1, lm.ldim),
            },
            ["frame", "end"],
            {"latent": {1: "frames"}, "conditioning": {1: "length"}},
        )
        export(
            decoder,
            out / "decoder.onnx",
            {"latent": torch.randn(1, 2, lm.ldim)},
            ["audio"],
            {"latent": {1: "frames"}, "audio": {2: "samples"}},
        )
    (out / "state.json").write_text(
        json.dumps({"step": step.memory.manifest(), "decoder": decoder.memory.manifest()})
    )
    # Only the language model: in 8 bits the decoder hisses while it speaks (its error is
    # 17 dB below the speech), and full precision costs only 25 MB more.
    quantize_dynamic(out / "step.onnx", out / "step-int8.onnx", weight_type=QuantType.QInt8)
    if theirs is None:
        print("No access to kyutai/pocket-tts: no voices made and nothing checked.")
        return
    prompt = np.load(out / "voices" / f"{next(iter(VOICES))}.npy")
    for suffix in ("", "-int8"):
        compare(f"step{suffix}", generate(model, out, suffix, prompt, noise), theirs)
    for name in ("step.onnx", "decoder-int8.onnx"):  # not shipped
        (out / name).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
