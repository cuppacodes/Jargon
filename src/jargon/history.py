"""Recent dictations, kept in memory only (never written to disk), when the user turns it on."""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime

KEEP = 10


class History:
    def __init__(self, on: bool = False) -> None:
        self._entries: deque[tuple[datetime, str]] = deque(maxlen=KEEP)
        self._lock = threading.Lock()
        self.on = on

    def turn(self, on: bool) -> None:
        """Turning it off forgets everything."""
        with self._lock:
            self.on = on
            if not on:
                self._entries.clear()

    def add(self, text: str, when: datetime | None = None) -> None:
        with self._lock:
            if self.on and text:
                self._entries.appendleft((when or datetime.now(), text))

    def entries(self) -> list[tuple[datetime, str]]:
        """Newest first."""
        with self._lock:
            return list(self._entries)

    def latest(self) -> str | None:
        with self._lock:
            return self._entries[0][1] if self._entries else None
