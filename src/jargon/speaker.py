"""Read text aloud with Kyutai's Pocket TTS, exported to ONNX by packaging/export-speaker.py.

Text is split into sentences, as the model was trained on; each sentence is spoken in pieces
of a few frames, so audio starts within a fraction of a second.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np

SAMPLE_RATE = 24_000
LATENT = 32  # numbers per frame (12.5 frames a second)
WIDTH = 1024  # the language model's width
TEMPERATURE = 0.3  # Kyutai's choice for this model
END_SCORE = -4.0  # the model has finished the sentence once its stop score passes this
FIRST_POSSIBLE_END = 6  # frames before the stop score counts
MAX_TOKENS = 50  # per piece of text; longer ones are split
PIECE_FRAMES = 4  # frames decoded at a time once speaking (0.32 s)
FADE = SAMPLE_RATE // 200  # the decoder clicks as it starts: fade the first 5 ms in

VOICES_DIR = Path(__file__).parent / "voices"
VOICES = ("p286", "p269")  # VCTK speakers; ui.VOICE_NAMES says who they are


class Speaker:
    def __init__(self, folder: Path, threads: int) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1

        def session(name: str) -> ort.InferenceSession:
            return ort.InferenceSession(
                str(folder / name), options, providers=["CPUExecutionProvider"]
            )

        self._step = session("step-int8.onnx")
        self._decoder = session("decoder.onnx")  # in 8 bits it hisses while speaking
        self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self._text = np.load(folder / "text.npy")
        self._memory = json.loads((folder / "state.json").read_text())
        self._voices: dict[str, list[np.ndarray]] = {}
        self._rng = np.random.default_rng()

    def speak(self, text: str, voice: str, stop: threading.Event) -> Iterator[np.ndarray]:
        """Audio for `text`, piece by piece, until it ends or `stop` is set."""
        for piece in pieces(text, self._count):
            if stop.is_set():
                return
            yield from self._sentence(piece, self._voice(voice), stop)

    def _voice(self, name: str) -> list[np.ndarray]:
        """The model's memory after hearing the voice, worked out once."""
        if name not in self._voices:
            prompt = np.load(VOICES_DIR / f"{name}.npy").astype(np.float32)
            _, _, self._voices[name] = self._call(self._empty("step"), None, prompt)
        return self._voices[name]

    def _sentence(
        self, text: str, voice: list[np.ndarray], stop: threading.Event
    ) -> Iterator[np.ndarray]:
        words = len(text.split())
        tokens = self._tokenizer.encode(text).ids
        _, _, memory = self._call(voice, None, self._text[tokens][None])
        decoder = self._empty("decoder")
        after_end = (3 if words <= 4 else 1) + 2
        latent = np.full((1, 1, LATENT), np.nan, np.float32)
        frames, ended, first = [], None, True
        for i in range(int((len(tokens) / 3 + 2) * 12.5)):  # Kyutai's limit
            if stop.is_set():
                return
            latent, score, memory = self._call(memory, latent, None)
            if ended is None and score > END_SCORE and i >= FIRST_POSSIBLE_END:
                ended = i
            if ended is not None and i >= ended + after_end:
                break
            frames.append(latent)
            if len(frames) >= (2 if first else PIECE_FRAMES):
                audio, decoder = self._decode(frames, decoder)
                if first:
                    audio[:FADE] *= np.linspace(0, 1, FADE, dtype=np.float32)
                yield audio
                frames, first = [], False
        if frames:
            yield self._decode(frames, decoder)[0]

    def _call(self, memory, latent, conditioning):
        if latent is None:
            latent = np.zeros((1, 0, LATENT), np.float32)
        if conditioning is None:
            conditioning = np.zeros((1, 0, WIDTH), np.float32)
        noise = self._rng.normal(0, TEMPERATURE**0.5, (1, LATENT)).astype(np.float32)
        inputs = {"latent": latent, "conditioning": conditioning, "noise": noise}
        result = self._step.run(None, inputs | _state(memory))
        return result[0], float(result[1][0, 0]), result[2:]

    def _decode(self, frames, memory):
        inputs = {"latent": np.concatenate(frames, axis=1)} | _state(memory)
        result = self._decoder.run(None, inputs)
        return result[0].reshape(-1), result[1:]

    def _empty(self, model: str) -> list[np.ndarray]:
        return [np.zeros(e["shape"], e["dtype"]) for e in self._memory[model]]

    def _count(self, text: str) -> int:
        return len(self._tokenizer.encode(text).ids)


def _state(memory: list[np.ndarray]) -> dict[str, np.ndarray]:
    return {f"state{i}": tensor for i, tensor in enumerate(memory)}


SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|(?<=[.!?…][\"'”’)\]])\s+")
CLAUSE_END = re.compile(r"(?<=[,;:])\s+")


def pieces(text: str, count) -> list[str]:
    """Split text into pieces of at most MAX_TOKENS (by `count`), on sentence ends where
    possible, joining short sentences as Kyutai does; each piece is tidied as the model
    expects (a capital first, a full stop last)."""
    text = re.sub(r"\s+", " ", text.replace("’", "'").replace("‘", "'")).strip()
    parts = []
    for sentence in SENTENCE_END.split(text):
        if count(sentence) > MAX_TOKENS:
            parts.extend(CLAUSE_END.split(sentence))
        elif sentence:
            parts.append(sentence)
    joined: list[str] = []
    for part in parts:
        if joined and count(joined[-1] + " " + part) <= MAX_TOKENS:
            joined[-1] += " " + part
        else:
            joined.append(part)
    return [_tidy(p) for p in joined if any(c.isalnum() for c in p)]


def _tidy(text: str) -> str:
    text = text[0].upper() + text[1:]
    core = text.rstrip("\"'”’)]» ")
    if core[-1] in ".!?…":
        return text
    if core[-1] in ",;:-–—":
        return core.rstrip(",;:-–— ") + "." + text[len(core) :].strip()
    return text + "."
