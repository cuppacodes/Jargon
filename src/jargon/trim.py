"""Loudness-based silence trimming. Pure numpy, no models."""

from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16_000
FRAME_SECONDS = 0.02
LOUDNESS_THRESHOLD = 0.01  # RMS, for float32 audio in [-1, 1]
MIN_VOICED_SECONDS = 0.3
PADDING_SECONDS = 0.2


def trim_silence(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray | None:
    """Cut quiet audio from both ends. Returns None if there is too little sound to transcribe."""
    frame = int(sample_rate * FRAME_SECONDS)
    n_frames = len(audio) // frame
    if n_frames == 0:
        return None

    frames = audio[: n_frames * frame].reshape(n_frames, frame)
    loud = np.sqrt(np.mean(frames**2, axis=1)) > LOUDNESS_THRESHOLD
    if loud.sum() * FRAME_SECONDS < MIN_VOICED_SECONDS:
        return None

    voiced = np.flatnonzero(loud)
    pad = int(sample_rate * PADDING_SECONDS)
    start = max(voiced[0] * frame - pad, 0)
    end = min((voiced[-1] + 1) * frame + pad, len(audio))
    return audio[start:end]
