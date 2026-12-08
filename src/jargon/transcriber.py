"""Speech-to-text with faster-whisper, loaded lazily and unloaded when idle."""

from __future__ import annotations

import contextlib
import ctypes
import gc
import logging
import sys
import threading
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)


class ModelMissingError(RuntimeError):
    pass


class Transcriber:
    def __init__(self, model_path: Path, threads: int) -> None:
        self._model_path = model_path
        self._threads = threads
        self._model = None
        self._lock = threading.Lock()

    def check(self) -> None:
        if not (self._model_path / "model.bin").exists():
            raise ModelMissingError(
                f"Model not found at {self._model_path}. Run `jargon download`."
            )

    def load(self) -> None:
        """Load the model if needed. Never touches the network."""
        with self._lock:
            if self._model is not None:
                return
            self.check()
            from faster_whisper import WhisperModel  # heavy import, keep it lazy

            log.info("Loading model from %s", self._model_path)
            self._model = WhisperModel(
                str(self._model_path),
                device="cpu",
                compute_type="int8",
                cpu_threads=self._threads,
                local_files_only=True,
            )

    def unload(self) -> None:
        with self._lock:
            if self._model is None:
                return
            log.info("Unloading idle model")
            self._model = None
        gc.collect()
        _release_freed_memory()

    def transcribe(self, audio: np.ndarray) -> str:
        self.load()
        with self._lock:
            segments, _info = self._model.transcribe(
                audio, language="en", condition_on_previous_text=False
            )
            return " ".join(s.text.strip() for s in segments).strip()


def _release_freed_memory() -> None:
    """glibc keeps freed memory reserved; ask it to return it to the OS (~160 MB on Linux)."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL("libc.so.6").malloc_trim(0)


def download(model: str, target: Path) -> Path:
    """Fetch a model from Hugging Face into `target`. The only network access in Jargon."""
    from faster_whisper import download_model

    target.mkdir(parents=True, exist_ok=True)
    return Path(download_model(model, output_dir=str(target)))
