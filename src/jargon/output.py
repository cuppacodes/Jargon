"""Deliver text to the user: the clipboard, or simulated typing into the focused app."""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Callable
from enum import StrEnum
from functools import cache

from jargon import clipboard
from jargon.config import IS_LINUX, IS_MACOS
from jargon.hotkey import may_type, request_typing_permission


class Delivered(StrEnum):
    """Where a dictation went."""

    TYPED = "typed"
    COPIED = "copied"  # also when typing was asked for but isn't possible
    NOTE = "note"


Output = Callable[[str], Delivered]  # delivers text, returns where it went

log = logging.getLogger(__name__)


class OutputError(RuntimeError):
    pass


def _run(cmd: list[str]) -> None:
    if shutil.which(cmd[0]) is None:
        raise OutputError(f"'{cmd[0]}' is not installed")
    subprocess.run(cmd, check=True)


def type_text(text: str) -> Delivered:
    if IS_LINUX:
        try:
            _run(["ydotool", "type", "--", text])  # GNOME blocks app-level typing
        except (OutputError, subprocess.CalledProcessError) as e:
            log.warning("ydotool can't type (%s); copied to the clipboard instead", e)
            clipboard.copy(text.strip())
            return Delivered.COPIED
    elif IS_MACOS and not may_type():
        log.warning("No typing permission; copied to the clipboard instead")
        clipboard.copy(text.strip())
        return Delivered.COPIED
    else:
        keyboard().type(text)
    return Delivered.TYPED


@cache
def keyboard() -> object:
    """Reads the keyboard layout, which macOS only allows on the main thread (else it crashes)."""
    from pynput.keyboard import Controller

    return Controller()


def make_output(mode: str) -> Output:
    """Call this on the main thread; the result works on any."""
    if mode == "type":
        if IS_MACOS:
            keyboard()
            request_typing_permission()
        # Trailing space so consecutive dictations don't run together.
        return lambda text: type_text(text + " ")

    def copy(text: str) -> Delivered:
        clipboard.copy(text)
        return Delivered.COPIED

    return copy
