"""Audible feedback: short generated beeps, no sound files."""

from __future__ import annotations

import logging

import numpy as np

log = logging.getLogger(__name__)

RATE = 44_100


def _tone(*freqs: float, seconds: float = 0.08) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    fade = np.minimum(1.0, np.minimum(t, t[::-1]) / 0.01)  # 10 ms fade to avoid clicks
    parts = [0.3 * np.sin(2 * np.pi * f * t) * fade for f in freqs]
    return np.concatenate(parts).astype(np.float32)


START = _tone(660, 880)
STOP = _tone(880, 660)
ERROR = _tone(220, 220, seconds=0.15)
DONE = _tone(1320, 1760, seconds=0.06)  # text is ready: typed or on the clipboard


class Feedback:
    def __init__(self, enabled: bool = True) -> None:
        self._enabled = enabled

    def start(self) -> None:
        self._play(START)

    def stop(self) -> None:
        self._play(STOP)

    def done(self) -> None:
        self._play(DONE)

    def error(self, wait: bool = False) -> None:
        self._play(ERROR, wait)

    def _play(self, sound: np.ndarray, wait: bool = False) -> None:
        if not self._enabled:
            return
        try:
            import sounddevice as sd

            sd.play(sound, RATE, blocking=wait)
        except Exception as e:  # feedback must never break dictation
            log.warning("Could not play sound: %s", e)
