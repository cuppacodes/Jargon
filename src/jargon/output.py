"""Deliver text to the user: the clipboard, or simulated typing into the focused app."""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Callable
from enum import StrEnum
from functools import cache

from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS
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


def _run(cmd: list[str], data: bytes | None = None) -> None:
    if shutil.which(cmd[0]) is None:
        raise OutputError(f"'{cmd[0]}' is not installed")
    subprocess.run(cmd, input=data, check=True)


def copy_to_clipboard(text: str) -> None:
    if IS_WINDOWS:
        _run(["clip"], text.encode("utf-16"))  # clip.exe reads UTF-16 with a BOM
    elif IS_MACOS:
        _run(["pbcopy"], text.encode())
    else:
        _run(["wl-copy"], text.encode())


def type_text(text: str) -> Delivered:
    if IS_LINUX:
        try:
            _run(["ydotool", "type", "--", text])  # GNOME blocks app-level typing
        except (OutputError, subprocess.CalledProcessError) as e:
            log.warning("ydotool can't type (%s); copied to the clipboard instead", e)
            copy_to_clipboard(text.strip())
            return Delivered.COPIED
    elif IS_MACOS and not may_type():
        log.warning("No typing permission; copied to the clipboard instead")
        copy_to_clipboard(text.strip())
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
        copy_to_clipboard(text)
        return Delivered.COPIED

    return copy
