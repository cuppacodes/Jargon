"""Finding speech and evening out its loudness. Pure numpy, no models."""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

SAMPLE_RATE = 16_000
FRAME_SECONDS = 0.02
# Speech is what stands out from the background (RMS, for float32 audio in [-1, 1]), within
# these limits: quiet microphones need a low bar, and a loud one is never held to a higher bar.
QUIETEST_SPEECH = 0.0006
LOUDNESS_THRESHOLD = 0.01
ABOVE_BACKGROUND = 4  # about 12 dB
MIN_VOICED_SECONDS = 0.3
# The model hears words in half a second of noise ("Okay."), but not in a second or more.
MIN_UNSURE_SECONDS = 1.0
PADDING_SECONDS = 0.2
# Evening out: the voice's loudness is followed over about a second, and stretches more than
# 6 dB quieter than the loudest (say, after moving away from the mic) are lifted to that, by
# at most 26 dB. Speech that is already even is left alone: lifting it made a few words worse.
LEVEL_WINDOW_SECONDS = 1.0
LEEWAY = 2.0  # 6 dB
MAX_LIFT = 20.0


def prepare(
    audio: np.ndarray, last: bool = False, sample_rate: int = SAMPLE_RATE
) -> np.ndarray | None:
    """Audio ready for the model, or None if there is too little speech to transcribe.

    Nothing is cut off: a voice that fades as you move away looks like silence by loudness
    alone, and the model ignores real silence anyway. last: this is the end of the dictation,
    so faint audio gets its chance with the model, if it is long enough not to fool it.
    """
    frame = int(sample_rate * FRAME_SECONDS)
    if len(audio) // frame == 0:
        return None
    heard = _loud_frames(audio, frame).sum() * FRAME_SECONDS >= MIN_VOICED_SECONDS
    long_enough = len(audio) >= MIN_UNSURE_SECONDS * sample_rate
    any_sound = np.abs(audio).max() > QUIETEST_SPEECH  # not a muted mic
    if not heard and not (last and long_enough and any_sound):
        return None
    return even_out(audio, sample_rate)


def even_out(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Lift much quieter stretches of speech towards the loudest one; never turn anything down."""
    frame = int(sample_rate * FRAME_SECONDS)
    rms = _frame_rms(audio, frame)
    if rms.size == 0:
        return audio
    window = max(int(LEVEL_WINDOW_SECONDS / FRAME_SECONDS), 1)
    loudness = _moving_mean(_moving_max(rms, window), window // 2)  # bridges gaps between words
    floor = max(np.percentile(rms, 10), 1e-5) * 8  # don't lift pauses into loud hiss
    target = np.percentile(loudness, 95) / LEEWAY
    gain = np.clip(target / np.maximum(loudness, floor), 1.0, MAX_LIFT)
    centres = np.arange(rms.size) * frame + frame / 2
    lifted = audio * np.interp(np.arange(len(audio)), centres, gain)
    return np.clip(lifted, -1.0, 1.0).astype(np.float32)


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
    rms = _frame_rms(audio, frame)
    background = np.percentile(rms, 10)
    threshold = np.clip(background * ABOVE_BACKGROUND, QUIETEST_SPEECH, LOUDNESS_THRESHOLD)
    return rms > threshold


def _frame_rms(audio: np.ndarray, frame: int) -> np.ndarray:
    n_frames = len(audio) // frame
    return np.sqrt(np.mean(audio[: n_frames * frame].reshape(n_frames, frame) ** 2, axis=1))


def _moving_max(values: np.ndarray, width: int) -> np.ndarray:
    padded = np.pad(values, (width // 2, width - 1 - width // 2), mode="edge")
    return sliding_window_view(padded, width).max(axis=1)


def _moving_mean(values: np.ndarray, width: int) -> np.ndarray:
    padded = np.pad(values, (width // 2, width - 1 - width // 2), mode="edge")
    return sliding_window_view(padded, width).mean(axis=1)
