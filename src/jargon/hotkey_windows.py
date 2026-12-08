"""Windows-only global hotkey. On Linux, bind `jargon toggle` in GNOME's keyboard settings."""

from __future__ import annotations

from collections.abc import Callable


def listen(hotkey: str, callback: Callable[[], None]) -> None:
    """Start a background listener calling `callback` whenever `hotkey` is pressed."""
    from pynput.keyboard import GlobalHotKeys

    GlobalHotKeys({hotkey: callback}).start()
