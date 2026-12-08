"""Speech-to-text engines, loaded lazily and unloaded when idle.

Two engines share one interface:
- parakeet: NVIDIA Parakeet TDT 0.6B v2 (int8, via onnx-asr). Most accurate and fastest.
- whisper:  faster-whisper models such as distil-small.en. Smaller in memory.
"""

from __future__ import annotations

import contextlib
import ctypes
import gc
import logging
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

PARAKEET_REPO = "istupakov/parakeet-tdt-0.6b-v2-onnx"
PARAKEET_REVISION = "0bbb45a3365852604aef28b538a8f066f4ccaa85"
PARAKEET_FILES = [
    "config.json",
    "vocab.txt",
    "encoder-model.int8.onnx",
    "decoder_joint-model.int8.onnx",
]

# A file that proves each engine's model is fully present.
MARKER = {"parakeet": "encoder-model.int8.onnx", "whisper": "model.bin"}

Recognize = Callable[[np.ndarray], str]


class ModelMissingError(RuntimeError):
    pass


class Transcriber:
    def __init__(self, model_path: Path, threads: int, engine: str = "parakeet") -> None:
        self._model_path = model_path
        self._threads = threads
        self._engine = engine
        self._recognize: Recognize | None = None
        self._lock = threading.Lock()

    def check(self) -> None:
        if not (self._model_path / MARKER[self._engine]).exists():
            raise ModelMissingError(
                f"Model not found at {self._model_path}. Run `jargon download`."
            )

    def load(self) -> None:
        """Load the model if needed. Never touches the network."""
        with self._lock:
            if self._recognize is not None:
                return
            self.check()
            log.info("Loading %s model from %s", self._engine, self._model_path)
            loader = _load_parakeet if self._engine == "parakeet" else _load_whisper
            self._recognize = loader(self._model_path, self._threads)

    def unload(self) -> None:
        with self._lock:
            if self._recognize is None:
                return
            log.info("Unloading idle model")
            self._recognize = None
        gc.collect()
        _release_freed_memory()

    def transcribe(self, audio: np.ndarray) -> str:
        self.load()
        with self._lock:
            return self._recognize(audio).strip()


def _load_whisper(path: Path, threads: int) -> Recognize:
    from faster_whisper import WhisperModel  # heavy imports stay lazy

    model = WhisperModel(
        str(path), device="cpu", compute_type="int8", cpu_threads=threads, local_files_only=True
    )

    def recognize(audio: np.ndarray) -> str:
        segments, _info = model.transcribe(audio, language="en", condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments)

    return recognize


def _load_parakeet(path: Path, threads: int) -> Recognize:
    import onnx_asr
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    model = onnx_asr.load_model(
        "nemo-parakeet-tdt-0.6b-v2",
        path,
        quantization="int8",
        sess_options=options,
        # Plain CPU everywhere: some builds (e.g. nixpkgs) enable accelerators by default
        # that fail on this model.
        providers=["CPUExecutionProvider"],
    )
    return lambda audio: model.recognize(audio, sample_rate=16_000)


def _release_freed_memory() -> None:
    """glibc keeps freed memory reserved; ask it to return it to the OS (~160 MB on Linux)."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL("libc.so.6").malloc_trim(0)


def download(engine: str, model: str, target: Path) -> Path:
    """Fetch a model from Hugging Face into `target`. The only network access in Jargon."""
    target.mkdir(parents=True, exist_ok=True)
    if engine == "parakeet":
        from huggingface_hub import snapshot_download

        snapshot_download(
            PARAKEET_REPO,
            revision=PARAKEET_REVISION,
            allow_patterns=PARAKEET_FILES,
            local_dir=str(target),
        )
        return target

    from faster_whisper import download_model

    return Path(download_model(model, output_dir=str(target)))
