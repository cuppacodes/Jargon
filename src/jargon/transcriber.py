"""Speech to text with NVIDIA Parakeet TDT 0.6B v2 (int8, via onnx-asr).

The model is loaded lazily and unloaded when idle. It is downloaded by `jargon download`
(downloads.SPEECH), or bundled with the app.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import numpy as np

from jargon.idle import Idle

log = logging.getLogger(__name__)

# A file that proves the model is fully present.
MARKER = "encoder-model.int8.onnx"

Recognize = Callable[[np.ndarray], str]


class ModelMissingError(RuntimeError):
    pass


class Transcriber:
    def __init__(self, model_path: Path, threads: int, idle_seconds: float = 0) -> None:
        """idle_seconds: unload the model this long after it was last used (0: never)."""
        self._model_path = model_path
        self._model: Idle[None, Recognize] = Idle(
            "speech model", lambda _: _load(model_path, threads), idle_seconds
        )

    def check(self) -> None:
        if not (self._model_path / MARKER).exists():
            raise ModelMissingError(
                f"Model not found at {self._model_path}. Run `jargon download`."
            )

    def load(self) -> None:
        """Load the model if needed (while the user speaks). Never touches the network."""
        self.check()
        self._model.use(None, lambda recognize: None)

    def transcribe(self, audio: np.ndarray) -> str:
        self.check()
        return self._model.use(None, lambda recognize: recognize(audio).strip())


def _load(path: Path, threads: int) -> Recognize:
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
