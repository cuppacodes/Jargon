"""Faster or slower speech at the same pitch (WSOLA), a piece at a time as it is made.

Speech is cut into overlapping windows; each is taken from the input `speed` times further on
than it lands in the output, nudged by up to a few milliseconds so it lines up with what came
before, and they are added back together.
"""

from __future__ import annotations

import numpy as np

WINDOW = 720  # 30 ms at 24 kHz
HOP = WINDOW // 2  # how far apart windows land in the output
SEARCH = 180  # how far a window may be nudged to line up (7.5 ms)


class Stretcher:
    def __init__(self, speed: float) -> None:
        self.speed = speed
        self._input = np.zeros(0, np.float32)
        self._start = 0  # where self._input starts, in the whole input
        self._output = np.zeros(WINDOW, np.float32)  # windows added, not yet given out
        self._windows = 0  # windows placed so far
        self._previous = 0  # where the last window was taken from, in the whole input
        self._window = np.hanning(WINDOW + 1)[:WINDOW].astype(np.float32)  # sums to 1 at HOP

    def add(self, audio: np.ndarray) -> np.ndarray:
        """Stretch the next piece; returns what is ready (which may be empty)."""
        if self.speed == 1:
            return audio
        self._input = np.concatenate([self._input, audio.astype(np.float32)])
        ready = []
        while (taken := self._next()) is not None:
            ready.append(self._place(taken))
        return np.concatenate(ready) if ready else np.zeros(0, np.float32)

    def finish(self) -> np.ndarray:
        """The rest, once there is no more input: the last window's fade (or, if there was
        too little to stretch, the input as it was). The last few milliseconds are dropped."""
        if self.speed == 1:
            return np.zeros(0, np.float32)
        return self._output[:HOP].copy() if self._windows else self._input.copy()

    def _next(self) -> int | None:
        """Where the next window comes from, if enough input has arrived."""
        aim = round(self._windows * HOP * self.speed)
        end = self._start + len(self._input)
        if aim + SEARCH + WINDOW > end or self._previous + HOP + WINDOW > end:
            return None
        if self._windows == 0:
            return aim
        follow = self._slice(self._previous + HOP, WINDOW)  # what would naturally come next
        low = max(aim - SEARCH, self._start)
        candidates = self._slice(low, aim + SEARCH + WINDOW - low)
        fit = np.correlate(candidates, follow, mode="valid")
        return low + int(np.argmax(fit))

    def _place(self, taken: int) -> np.ndarray:
        self._output += self._slice(taken, WINDOW) * self._window
        done, self._output = (
            self._output[:HOP].copy(),
            np.concatenate([self._output[HOP:], np.zeros(HOP, np.float32)]),
        )
        self._windows += 1
        self._previous = taken
        keep = self._previous - SEARCH - self._start  # input no window will need again
        if keep > 0:
            self._input, self._start = self._input[keep:], self._start + keep
        return done

    def _slice(self, start: int, length: int) -> np.ndarray:
        return self._input[start - self._start : start - self._start + length]
