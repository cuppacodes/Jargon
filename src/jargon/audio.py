"""Microphone capture."""

from __future__ import annotations

import sys
import threading
import wave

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
        rescan()
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            device=self._device,
            callback=self._on_audio,
        )
        self._stream.start()

    def take(self) -> np.ndarray:
        """Audio recorded since the last take() or start(), without stopping."""
        with self._lock:
            chunks, self._chunks = self._chunks, []
        return np.concatenate(chunks)[:, 0] if chunks else np.zeros(0, dtype=np.float32)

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


def rescan() -> None:
    """Look at the microphones as they are now. PortAudio lists them once, when it starts, so
    headphones connected later (AirPods) would otherwise be missed, or their old entry used, and
    recording fails or hears nothing. Takes a few milliseconds. Not needed on Linux, where the
    default device follows the system's choice (and rescanning takes a quarter of a second)."""
    if sys.platform.startswith("linux"):
        return
    sd.stop()  # a feedback sound still playing
    sd._terminate()
    sd._initialize()


def read_wav(path: str) -> np.ndarray:
    """Read a 16-bit PCM WAV as 16 kHz mono float32, the format the model expects."""
    with wave.open(path, "rb") as f:
        if f.getsampwidth() != 2:
            raise ValueError("only 16-bit PCM WAV files are supported")
        rate, channels = f.getframerate(), f.getnchannels()
        pcm = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    audio = pcm.reshape(-1, channels).mean(axis=1) / 32768.0
    if rate != SAMPLE_RATE:
        positions = np.arange(0, len(audio), rate / SAMPLE_RATE)
        audio = np.interp(positions, np.arange(len(audio)), audio)
    return audio.astype(np.float32)
