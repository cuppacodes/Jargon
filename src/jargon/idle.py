"""A model that loads on first use and unloads after some minutes without use."""

from __future__ import annotations

import contextlib
import ctypes
import gc
import logging
import sys
import threading
from collections.abc import Callable
from typing import Generic, TypeVar

log = logging.getLogger(__name__)

K, T, R = TypeVar("K"), TypeVar("T"), TypeVar("R")


class Idle(Generic[K, T]):
    """Holds what load(key) returns while it is in use, one use at a time.

    A use with another key (the rewriter's other size) loads that instead. `seconds` after
    the last use it is dropped, and its memory given back; 0 keeps it.
    """

    def __init__(self, name: str, load: Callable[[K], T], seconds: float) -> None:
        self._name, self._load, self._seconds = name, load, seconds
        self._lock = threading.Lock()
        self._loaded: T | None = None
        self._key: K | None = None
        self._timer: threading.Timer | None = None

    def use(self, key: K, work: Callable[[T], R]) -> R:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            try:
                if self._loaded is None or self._key != key:
                    self._loaded = None  # let the old one go first
                    log.info("Loading the %s", self._name)
                    self._loaded, self._key = self._load(key), key
                return work(self._loaded)
            finally:
                if self._seconds > 0:
                    self._timer = threading.Timer(self._seconds, self.unload)
                    self._timer.daemon = True
                    self._timer.start()

    def unload(self) -> None:
        with self._lock:
            if self._loaded is None:
                return
            log.info("Unloading the idle %s", self._name)
            self._loaded = self._key = None
        gc.collect()
        _release_freed_memory()


def _release_freed_memory() -> None:
    """glibc keeps freed memory reserved; ask it to return it to the OS (~160 MB on Linux)."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.CDLL("libc.so.6").malloc_trim(0)
