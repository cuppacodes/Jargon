"""The text to read aloud: what is selected, or else what is on the clipboard.

Linux reads the selection directly (GNOME's primary selection). macOS and Windows have no
such thing, so Jargon presses copy and puts the clipboard back afterwards; macOS allows that
only with the typing permission, so without it the clipboard is read instead.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import time

from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS
from jargon.hotkey import may_type

log = logging.getLogger(__name__)

COPY_WAIT = 0.5  # how long to wait for the app to copy the selection


def text() -> str:
    """The selected text, or the clipboard's if nothing is selected (or can't be copied)."""
    if IS_LINUX:
        return _linux("--primary") or _linux()
    before = paste()
    if IS_MACOS and not may_type():
        return before
    count = _changes()
    _press_copy()
    deadline = time.monotonic() + COPY_WAIT
    while time.monotonic() < deadline:
        time.sleep(0.02)
        if _changes() != count and (copied := paste()):
            copy_to(before)  # the selection replaced it
            return copied
    return before


def paste() -> str:
    if IS_MACOS:
        return _output(["pbpaste"])
    if IS_WINDOWS:
        return _windows_clipboard()
    return _linux()


def copy_to(text: str) -> None:
    from jargon.output import copy_to_clipboard

    try:
        copy_to_clipboard(text)
    except Exception as e:
        log.warning("Could not put the clipboard back: %s", e)


def _changes() -> int:
    """How many times the clipboard has changed."""
    if IS_MACOS:
        from AppKit import NSPasteboard

        return int(NSPasteboard.generalPasteboard().changeCount())
    import ctypes

    return int(ctypes.windll.user32.GetClipboardSequenceNumber())


def _linux(*options: str) -> str:
    return _output(["wl-paste", "--no-newline", *options])


def _output(command: list[str]) -> str:
    if shutil.which(command[0]) is None:
        log.warning("'%s' is not installed", command[0])
        return ""
    result = subprocess.run(command, capture_output=True, timeout=2)
    return result.stdout.decode(errors="replace") if result.returncode == 0 else ""


def _press_copy() -> None:
    """Cmd+C or Ctrl+C. macOS sends exactly these keys; on Windows the hotkey's own keys may
    still be held, so they are let go first (else it would be Ctrl+Alt+C)."""
    from pynput.keyboard import Key

    from jargon.output import keyboard as get_keyboard

    keyboard = get_keyboard()
    if IS_WINDOWS:
        for key in (Key.alt, Key.shift, Key.cmd):
            keyboard.release(key)
    with keyboard.pressed(Key.cmd if IS_MACOS else Key.ctrl):
        keyboard.tap("c")


def _windows_clipboard() -> str:
    import ctypes

    CF_UNICODETEXT = 13
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_wchar_p
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        text = kernel32.GlobalLock(handle) or ""
        kernel32.GlobalUnlock(handle)
        return text
    finally:
        user32.CloseClipboard()
