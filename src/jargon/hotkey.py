"""Global hotkey for Windows and macOS. On Linux, bind `jargon toggle` in GNOME's settings."""

from __future__ import annotations

import logging
from collections.abc import Callable

from jargon.config import IS_MACOS

log = logging.getLogger(__name__)


def listen(hotkey: str, callback: Callable[[], None]) -> None:
    """Start a background listener calling `callback` whenever `hotkey` is pressed."""
    from pynput.keyboard import GlobalHotKeys

    if IS_MACOS:
        _request_macos_permissions()
    GlobalHotKeys({hotkey: callback}).start()


def _request_macos_permissions() -> None:
    """Ask macOS for the permissions the hotkey and typing need.

    Each request adds Jargon to System Settings > Privacy & Security and shows a prompt,
    so nobody has to add it by hand. Until they are granted, the hotkey never fires.
    """
    try:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
        from Quartz import CGPreflightListenEventAccess, CGRequestListenEventAccess
    except ImportError:
        log.warning("Cannot check macOS permissions (pyobjc missing)")
        return

    if not AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}):
        log.warning("Waiting for Accessibility permission (System Settings > Privacy & Security)")
    if not CGPreflightListenEventAccess():
        CGRequestListenEventAccess()
        log.warning(
            "Waiting for Input Monitoring permission (System Settings > Privacy & Security)"
        )
