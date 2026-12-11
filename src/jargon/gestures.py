"""Tells taps from holds: a single press, a double or triple tap, or a hold of a key combination.

A press acts at once when nothing else is set on its keys. Otherwise it waits: for the key
to be let go if a hold is set (on Linux, where Jargon only hears presses, there are no holds),
and for TAP_SECONDS more if a longer tap is set.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from jargon.hotkey import split

log = logging.getLogger(__name__)

TAPS = {"": 1, "double": 2, "triple": 3}


class Gestures:
    def __init__(
        self,
        keys: dict[str, str],
        run: Callable[[str], None],
        tap_seconds: float = 0.3,
        hold_seconds: float = 0.5,
        timer: Callable[[float, Callable[[], None]], threading.Timer] = threading.Timer,
    ) -> None:
        """keys: hotkey -> command, e.g. {'double <ctrl>+<alt>+j': 'style email'}."""
        self._run, self._timer = run, timer
        self._tap, self._hold = tap_seconds, hold_seconds
        self._commands: dict[str, dict[str, str]] = {}  # combo -> gesture -> command
        for hotkey, command in keys.items():
            gesture, combo = split(hotkey)
            self._commands.setdefault(combo, {})[gesture] = command
        self._lock = threading.Lock()
        self._taps: dict[str, int] = {}  # combo -> taps so far
        self._down: set[str] = set()
        self._held: set[str] = set()  # combos whose hold has run
        self._waiting: dict[str, threading.Timer] = {}

    def combos(self) -> list[str]:
        return list(self._commands)

    def press(self, combo: str, releases: bool = True) -> None:
        """releases: whether release() will follow (not on Linux)."""
        with self._lock:
            if combo not in self._commands or combo in self._down:
                return
            self._cancel(combo)
            self._taps[combo] = self._taps.get(combo, 0) + 1
            if releases:
                self._down.add(combo)  # so a key repeating while held is no new press
            if releases and "hold" in self._commands[combo]:
                self._wait(combo, self._hold, lambda: self._held_long(combo))
            else:
                self._tapped(combo)

    def release(self, combo: str) -> None:
        with self._lock:
            if combo not in self._down:
                return
            self._down.discard(combo)
            if "hold" not in self._commands[combo]:
                return  # the press decided
            self._cancel(combo)
            if combo in self._held:
                self._held.discard(combo)
            else:
                self._tapped(combo)

    def stop(self) -> None:
        with self._lock:
            for combo in list(self._waiting):
                self._cancel(combo)

    def _tapped(self, combo: str) -> None:
        """Run the tap now if no longer one is set on these keys, else wait for another."""
        taps = self._taps[combo]
        longest = max((TAPS[g] for g in self._commands[combo] if g in TAPS), default=0)
        if taps >= longest:
            self._fire(combo, taps)
        else:
            self._wait(combo, self._tap, lambda: self._fire_later(combo))

    def _held_long(self, combo: str) -> None:
        with self._lock:
            self._waiting.pop(combo, None)
            if combo in self._down:
                self._held.add(combo)
                self._taps.pop(combo, None)
                self._start(self._commands[combo]["hold"])

    def _fire_later(self, combo: str) -> None:
        with self._lock:
            self._waiting.pop(combo, None)
            self._fire(combo, self._taps.get(combo, 0))

    def _fire(self, combo: str, taps: int) -> None:
        self._taps.pop(combo, None)
        gesture = next((g for g, n in TAPS.items() if n == taps), None)
        command = self._commands[combo].get(gesture) if gesture is not None else None
        if command:
            self._start(command)

    def _start(self, command: str) -> None:
        # Opening the microphone takes a moment; don't hold up the keyboard meanwhile.
        threading.Thread(target=self._run, args=(command,), daemon=True).start()

    def _wait(self, combo: str, seconds: float, then: Callable[[], None]) -> None:
        timer = self._timer(seconds, then)
        timer.daemon = True
        self._waiting[combo] = timer
        timer.start()

    def _cancel(self, combo: str) -> None:
        timer = self._waiting.pop(combo, None)
        if timer:
            timer.cancel()
