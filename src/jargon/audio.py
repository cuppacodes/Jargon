"""Microphone capture."""

from __future__ import annotations

import threading

import numpy as np
import sounddevice as sd

from jargon.trim import SAMPLE_RATE


class Recorder:
    """Records 16 kHz mono float32 audio from the microphone between start() and stop()."""

    def __init__(self, device: str = "") -> None:
        self._device = device or None
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream: sd.InputStream | None = None

    def start(self) -> None:
        self._chunks = []
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            device=self._device,
            callback=self._on_audio,
        )
        self._stream.start()

    def stop(self) -> np.ndarray:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        with self._lock:
            chunks, self._chunks = self._chunks, []
        return np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, dtype=np.float32)

    def _on_audio(self, data: np.ndarray, _frames: int, _time: object, _status: object) -> None:
        with self._lock:
            self._chunks.append(data.copy())
