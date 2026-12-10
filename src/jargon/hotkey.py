"""Global hotkey for Windows and macOS. On Linux, bind `jargon toggle` in GNOME's settings."""

from __future__ import annotations

import logging
import platform
from collections.abc import Callable

from jargon.config import IS_MACOS

log = logging.getLogger(__name__)

# Friendly names people type -> pynput's names, and how macOS shows each modifier.
MODIFIERS = {
    "ctrl": "<ctrl>",
    "control": "<ctrl>",
    "alt": "<alt>",
    "option": "<alt>",
    "opt": "<alt>",
    "cmd": "<cmd>",
    "command": "<cmd>",
    "shift": "<shift>",
}
MAC_SYMBOLS = {"<ctrl>": "⌃", "<alt>": "⌥", "<shift>": "⇧", "<cmd>": "⌘"}
NAMED_KEYS = {"space", *(f"f{n}" for n in range(1, 13))}


def listen(hotkey: str, callback: Callable[[], None], types: bool) -> Callable[[], None]:
    """Start calling `callback` whenever `hotkey` is pressed. Returns a function to stop.

    types: whether Jargon will also type, which needs one more permission on macOS.
    """
    from pynput.keyboard import GlobalHotKeys

    if IS_MACOS:
        request_macos_permissions(types)
    listener = GlobalHotKeys({hotkey: callback})
    listener.start()
    return listener.stop


def parse(text: str) -> str:
    """'ctrl+option+j' -> '<ctrl>+<alt>+j'. Raises ValueError with a readable reason."""
    parts = [p.strip().lower() for p in text.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError("Use at least one modifier and a key, e.g. ctrl+option+j")
    *mods, key = parts
    unknown = [m for m in mods if m not in MODIFIERS]
    if unknown:
        raise ValueError(f"Unknown modifier '{unknown[0]}'; use ctrl, option, cmd or shift")
    if not (len(key) == 1 and key.isalnum()) and key not in NAMED_KEYS:
        raise ValueError(f"Unknown key '{key}'; use a letter, digit, space or F1-F12")
    named = f"<{key}>" if key in NAMED_KEYS else key
    return "+".join([*dict.fromkeys(MODIFIERS[m] for m in mods), named])


def describe(hotkey: str) -> str:
    """'<ctrl>+<alt>+j' -> '⌃⌥J', the way macOS menus show shortcuts."""
    *mods, key = hotkey.split("+")
    return "".join(MAC_SYMBOLS.get(m, m) for m in mods) + key.strip("<>").upper()


def describe_windows(hotkey: str) -> str:
    """'<ctrl>+<alt>+j' -> 'Ctrl+Alt+J', the way Windows menus show shortcuts."""
    *mods, key = hotkey.split("+")
    return "+".join([*(m.strip("<>").capitalize() for m in mods), key.strip("<>").upper()])


def friendly(hotkey: str) -> str:
    """'<ctrl>+<alt>+j' -> 'ctrl+option+j', for editing."""
    names = {"<ctrl>": "ctrl", "<alt>": "option", "<cmd>": "cmd", "<shift>": "shift"}
    *mods, key = hotkey.split("+")
    return "+".join([*(names.get(m, m) for m in mods), key.strip("<>")])


def typing_permission() -> str:
    """macOS 27.3 moved the right to type into other apps out of Accessibility."""
    version = tuple(int(n) for n in (platform.mac_ver()[0] or "0").split(".")[:2])
    return "System & App Protection Override" if version >= (27, 3) else "Accessibility"


def missing_macos_permissions(types: bool) -> list[str]:
    """Names of the Privacy & Security lists Jargon still needs to be in."""
    try:
        from ApplicationServices import AXIsProcessTrusted
        from Quartz import CGPreflightListenEventAccess
    except ImportError:
        return []
    missing = []
    if not CGPreflightListenEventAccess():
        missing.append("Input Monitoring")
    if types and not AXIsProcessTrusted():
        missing.append(typing_permission())
    return missing


def request_macos_permissions(types: bool) -> None:
    """Ask macOS to list Jargon under Input Monitoring and, if it types, the typing permission.

    On some macOS versions this shows a prompt; on others Jargon must be added by hand
    (see the menu-bar app's setup note).
    """
    try:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
        from Quartz import CGPreflightListenEventAccess, CGRequestListenEventAccess
    except ImportError:
        log.warning("Cannot check macOS permissions (pyobjc missing)")
        return

    if types and not AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}):
        log.warning(
            "Waiting for %s permission (System Settings > Privacy & Security)", typing_permission()
        )
    if not CGPreflightListenEventAccess():
        CGRequestListenEventAccess()
        log.warning(
            "Waiting for Input Monitoring permission (System Settings > Privacy & Security)"
        )
