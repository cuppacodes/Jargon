"""The optional rewriter: Qwen3.5 (Apache 2.0), 4-bit ONNX, following a style's instruction.

Two sizes, either downloaded from the menu or with `jargon download --rewriter small|large`:
small (0.8B, 0.55 GB, a few seconds) and large (2B, 1.5 GB, better but slower). The large one
is used when both are there. Never bundled; runs on the same onnxruntime as the speech model.
"""

from __future__ import annotations

import logging
import re
import time

import numpy as np

from jargon.downloads import LARGE, SMALL, Download
from jargon.idle import Idle

log = logging.getLogger(__name__)

SYSTEM = (
    "You rewrite text that the user dictated. Follow the user's instruction and reply with only "
    "the rewritten text: no comments, no questions, no refusals, nothing invented. If the "
    "instruction does not fit the text, return the text with its grammar fixed."
)
# A reply that starts like this is the model declining, not a rewrite.
REFUSAL = re.compile(
    r"(i cannot|i can't|i can not|i am unable to|i'm unable to|i won't|as an ai)\b"
    r".{0,40}\b(fulfil|help|assist|rewrite|generate|do that|comply|provide)",
    re.I,
)
TIMEOUT_SECONDS = 30.0  # then the text is delivered as the rules left it


def installed(faster: bool = False) -> Download | None:
    """The size to use: the large one if it is there, unless the faster one is wanted and
    there too; None if neither is."""
    order = (SMALL, LARGE) if faster else (LARGE, SMALL)
    return next((size for size in order if size.installed()), None)


def clean(text: str) -> str:
    """Drop a preamble the model sometimes adds ("Here is the rewritten text:") and quotes.

    Raises ValueError if the model declined, so that the text is delivered as it was.
    """
    text = text.strip()
    if REFUSAL.match(text):
        raise ValueError(f"The rewriter declined: {text[:80]}")
    first, _, rest = text.partition("\n")
    preamble = r"(here is|here's|i have rewritten|i've rewritten|sure|certainly)\b"
    if rest.strip() and (re.match(preamble, first, re.I) or first.rstrip().endswith(":")):
        text = rest.strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    return text


class Rewriter:
    """Loads on first use and unloads after `idle_seconds` without a rewrite."""

    def __init__(self, threads: int = 4, idle_seconds: float = 600) -> None:
        self._model: Idle[Download, _Model] = Idle(
            "rewriter", lambda size: _Model(size, threads), idle_seconds
        )

    def rewrite(self, instruction: str, text: str, size: Download | None = None) -> str:
        """size: which rewriter; by default, installed()'s choice."""
        size = size or installed()
        if size is None:
            raise FileNotFoundError("The rewriter is not downloaded")
        return self._model.use(
            size, lambda model: clean(model.generate(instruction, text, TIMEOUT_SECONDS))
        )

    def unload(self) -> None:
        self._model.unload()


class _Model:
    def __init__(self, size: Download, threads: int) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        where = size.folder()
        self.tokenizer = Tokenizer.from_file(str(where / "tokenizer.json"))
        self.stop = {self.tokenizer.token_to_id(t) for t in ("<|im_end|>", "<|endoftext|>")}
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        cpu = ["CPUExecutionProvider"]  # as in transcriber.py: never OpenVINO or others
        split = (where / "onnx/embed_tokens_q4.onnx").exists()  # the large one, in two parts
        decoder = "onnx/decoder_model_merged_q4.onnx" if split else "onnx/model_q4.onnx"
        self.session = ort.InferenceSession(str(where / decoder), options, providers=cpu)
        self.embed = (
            ort.InferenceSession(str(where / "onnx/embed_tokens_q4.onnx"), options, providers=cpu)
            if split
            else None
        )
        self.inputs = {i.name: i for i in self.session.get_inputs()}
        self.outputs = [o.name for o in self.session.get_outputs()]
        # Each output after the logits is the state the next step reads back.
        self.feeds_back = [
            o.replace("present_", "past_").replace("present.", "past_key_values.")
            for o in self.outputs[1:]
        ]

    def _empty_state(self) -> dict[str, np.ndarray]:
        state = {}
        for name, i in self.inputs.items():
            if name.startswith("past_"):
                shape = [
                    1 if d == "batch_size" else 0 if isinstance(d, str) else d for d in i.shape
                ]
                state[name] = np.zeros(shape, np.float32)
        return state

    def generate(self, instruction: str, text: str, timeout: float) -> str:
        """Greedy decoding, thinking off, at most about twice the length of the text."""
        prompt = (
            f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n{instruction}\n\n{text}"
            "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        )
        feed = self.tokenizer.encode(prompt, add_special_tokens=False).ids
        limit = 2 * len(self.tokenizer.encode(text, add_special_tokens=False).ids) + 20
        deadline = time.monotonic() + timeout
        state, seen, out = self._empty_state(), 0, []
        for _ in range(limit):
            if time.monotonic() > deadline:
                raise TimeoutError(f"The rewriter took more than {timeout:.0f} s")
            seen += len(feed)
            ids = np.array([feed], np.int64)
            inputs = {"attention_mask": np.ones((1, seen), np.int64), **state}
            if self.embed is not None:
                inputs["inputs_embeds"] = self.embed.run(None, {"input_ids": ids})[0]
                positions = np.arange(seen - len(feed), seen, dtype=np.int64)[None]
                inputs["position_ids"] = np.stack([positions] * 3)
            else:
                inputs["input_ids"] = ids
            if "num_logits_to_keep" in self.inputs:
                inputs["num_logits_to_keep"] = np.array(1, np.int64)
            results = self.session.run(None, inputs)
            state = dict(zip(self.feeds_back, results[1:], strict=True))
            token = int(results[0][0, -1].argmax())
            if token in self.stop:
                break
            out.append(token)
            feed = [token]
        return self.tokenizer.decode(out)
