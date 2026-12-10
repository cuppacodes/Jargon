"""Global hotkey for Windows and macOS. On Linux, bind `jargon toggle` in GNOME's settings."""

from __future__ import annotations

import logging
import platform
import re
from collections.abc import Callable

from jargon.config import IS_MACOS, IS_WINDOWS

log = logging.getLogger(__name__)

# Names people type -> pynput's names.
MODIFIERS = {
    "ctrl": "<ctrl>",
    "control": "<ctrl>",
    "alt": "<alt>",
    "option": "<alt>",
    "opt": "<alt>",
    "cmd": "<cmd>",
    "command": "<cmd>",
    "super": "<cmd>",
    "win": "<cmd>",
    "shift": "<shift>",
}
# How each system names its modifier keys.
NAMES = {
    "<ctrl>": "Ctrl",
    "<alt>": "Option" if IS_MACOS else "Alt",
    "<shift>": "Shift",
    "<cmd>": "Cmd" if IS_MACOS else "Win" if IS_WINDOWS else "Super",
}
NAMED_KEYS = {"space", *(f"f{n}" for n in range(1, 13))}
GNOME_NAMES = {"<ctrl>": "<Control>", "<alt>": "<Alt>", "<shift>": "<Shift>", "<cmd>": "<Super>"}


def listen(hotkey: str, callback: Callable[[], None], types: bool) -> Callable[[], None]:
    """Start calling `callback` whenever `hotkey` is pressed. Returns a function to stop.

    types: whether Jargon will also type, which needs a permission on macOS.
    """
    if IS_MACOS:
        from jargon import hotkey_macos

        if types:
            request_typing_permission()
        return hotkey_macos.listen(hotkey, callback)

    from pynput.keyboard import GlobalHotKeys

    listener = GlobalHotKeys({hotkey: callback})
    listener.start()
    return listener.stop


def parse(text: str) -> str:
    """'ctrl+alt+j' -> '<ctrl>+<alt>+j'. Raises ValueError with a readable reason."""
    parts = [p.strip().lower() for p in text.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"Use at least one modifier and a key, e.g. {example()}.")
    *mods, key = parts
    unknown = [m for m in mods if m not in MODIFIERS]
    if unknown:
        names = ", ".join(n.lower() for n in NAMES.values())
        raise ValueError(f"Unknown modifier '{unknown[0]}'. Use {names}.")
    if not (len(key) == 1 and key.isalnum()) and key not in NAMED_KEYS:
        raise ValueError(f"Unknown key '{key}'. Use a letter, digit, space or F1-F12.")
    named = f"<{key}>" if key in NAMED_KEYS else key
    return "+".join([*dict.fromkeys(MODIFIERS[m] for m in mods), named])


def describe(hotkey: str) -> str:
    """'<ctrl>+<alt>+j' -> 'Ctrl+Alt+J' ('Ctrl+Option+J' on macOS)."""
    *mods, key = hotkey.split("+")
    return "+".join([*(NAMES.get(m, m) for m in mods), key.strip("<>").capitalize()])


def friendly(hotkey: str) -> str:
    """'<ctrl>+<alt>+j' -> 'ctrl+alt+j', for typing into the Change shortcut box."""
    return describe(hotkey).lower()


def example() -> str:
    return " or ".join(friendly(h) for h in ("<ctrl>+<alt>+j", "<ctrl>+<shift>+<space>"))


def to_gnome(hotkey: str) -> str:
    """'<ctrl>+<alt>+j' -> '<Control><Alt>j', the way GNOME stores shortcuts."""
    *mods, key = hotkey.split("+")
    key = key.strip("<>")
    return "".join(GNOME_NAMES[m] for m in mods) + (
        key.upper() if key[0] == "f" and key[1:] else key
    )


def from_gnome(binding: str) -> str:
    """'<Control><Alt>j' -> '<ctrl>+<alt>+j'; empty if GNOME has no shortcut for Jargon."""
    mods = re.findall(r"<(\w+)>", binding)
    key = re.sub(r"<\w+>", "", binding).lower()
    if not key:
        return ""
    gnome = {"control": "ctrl", "primary": "ctrl", "alt": "alt", "shift": "shift", "super": "cmd"}
    return parse("+".join([*(gnome.get(m.lower(), m.lower()) for m in mods), key]))


def typing_permission() -> str:
    """macOS 27.3 moved the right to type into other apps out of Accessibility."""
    version = tuple(int(n) for n in (platform.mac_ver()[0] or "0").split(".")[:2])
    return "System & App Protection Override" if version >= (27, 3) else "Accessibility"


def may_type() -> bool:
    """macOS silently drops simulated keys from apps without permission."""
    try:
        from ApplicationServices import AXIsProcessTrusted
    except ImportError:
        return True
    return bool(AXIsProcessTrusted())


def request_typing_permission() -> None:
    """Ask macOS to list Jargon under the typing permission.

    On some macOS versions this shows a prompt; on others Jargon must be added by hand
    (see the menu-bar app's setup note).
    """
    try:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
    except ImportError:
        log.warning("Cannot check macOS permissions (pyobjc missing)")
        return
    if not AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}):
        log.warning(
            "Waiting for %s permission (System Settings > Privacy & Security)", typing_permission()
        )
