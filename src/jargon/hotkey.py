"""Global hotkey for Windows and macOS. On Linux, bind `jargon toggle` in GNOME's settings."""

from __future__ import annotations

from collections.abc import Callable


def listen(hotkey: str, callback: Callable[[], None]) -> None:
    """Start a background listener calling `callback` whenever `hotkey` is pressed.

    On macOS this needs Accessibility and Input Monitoring permission; without it,
    the listener starts but never fires.
    """
    from pynput.keyboard import GlobalHotKeys

    GlobalHotKeys({hotkey: callback}).start()
