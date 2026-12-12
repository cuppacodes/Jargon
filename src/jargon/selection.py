"""The text to read aloud: what is selected, or else what is on the clipboard.

Linux reads the selection directly (GNOME's primary selection). macOS and Windows have no
such thing, so Jargon presses copy and puts the clipboard back afterwards; macOS allows that
only with the typing permission, so without it the clipboard is read instead.
"""

from __future__ import annotations

import logging
import time

from jargon import clipboard
from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS
from jargon.hotkey import may_type

log = logging.getLogger(__name__)

COPY_WAIT = 0.5  # how long to wait for the app to copy the selection


def text() -> str:
    """The selected text, or the clipboard's if nothing is selected (or can't be copied)."""
    if IS_LINUX:
        return clipboard.paste(primary=True) or clipboard.paste()
    before = clipboard.paste()
    if IS_MACOS and not may_type():
        return before
    count = clipboard.changes()
    _press_copy()
    deadline = time.monotonic() + COPY_WAIT
    while time.monotonic() < deadline:
        time.sleep(0.02)
        if clipboard.changes() != count and (copied := clipboard.paste()):
            _put_back(before)  # the selection replaced it
            return copied
    return before


def _put_back(text: str) -> None:
    try:
        clipboard.copy(text)
    except Exception as e:
        log.warning("Could not put the clipboard back: %s", e)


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
