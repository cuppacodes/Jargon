"""Loudness-based silence trimming. Pure numpy, no models."""

from __future__ import annotations

import numpy as np

SAMPLE_RATE = 16_000
FRAME_SECONDS = 0.02
# Speech is what stands out from the background (RMS, for float32 audio in [-1, 1]), within
# these limits: quiet microphones need a low bar, and a loud one is never held to a higher bar.
QUIETEST_SPEECH = 0.002
LOUDNESS_THRESHOLD = 0.01
ABOVE_BACKGROUND = 4  # about 12 dB
MIN_VOICED_SECONDS = 0.3
PADDING_SECONDS = 0.2


def trim_silence(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray | None:
    """Cut quiet audio from both ends. Returns None if there is too little sound to transcribe."""
    frame = int(sample_rate * FRAME_SECONDS)
    n_frames = len(audio) // frame
    if n_frames == 0:
        return None

    loud = _loud_frames(audio, frame)
    if loud.sum() * FRAME_SECONDS < MIN_VOICED_SECONDS:
        return None

    voiced = np.flatnonzero(loud)
    pad = int(sample_rate * PADDING_SECONDS)
    start = max(voiced[0] * frame - pad, 0)
    end = min((voiced[-1] + 1) * frame + pad, len(audio))
    return audio[start:end]


PHRASE_PAUSE_SECONDS = 0.7


def find_phrase_end(
    audio: np.ndarray, pause_seconds: float = PHRASE_PAUSE_SECONDS, sample_rate: int = SAMPLE_RATE
) -> int | None:
    """Where a finished phrase ends: speech followed by at least `pause_seconds` of quiet.

    Returns the sample index to cut at (a little after the speech), or None if the
    speaker hasn't paused yet.
    """
    frame = int(sample_rate * FRAME_SECONDS)
    n_frames = len(audio) // frame
    if n_frames == 0:
        return None
    voiced = np.flatnonzero(_loud_frames(audio, frame))
    if voiced.size * FRAME_SECONDS < MIN_VOICED_SECONDS:
        return None
    quiet_after = n_frames - 1 - voiced[-1]
    if quiet_after * FRAME_SECONDS < pause_seconds:
        return None
    return min((voiced[-1] + 1) * frame + int(sample_rate * PADDING_SECONDS), len(audio))


def _loud_frames(audio: np.ndarray, frame: int) -> np.ndarray:
    """Which frames hold speech, judged against this recording's own background noise."""
    n_frames = len(audio) // frame
    rms = np.sqrt(np.mean(audio[: n_frames * frame].reshape(n_frames, frame) ** 2, axis=1))
    background = np.percentile(rms, 10)
    threshold = np.clip(background * ABOVE_BACKGROUND, QUIETEST_SPEECH, LOUDNESS_THRESHOLD)
    return rms > threshold
