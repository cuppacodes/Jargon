"""Hotkeys: their names, and listening for them on Windows and macOS (Linux: GNOME's shortcuts).

A hotkey is a key combination, '<ctrl>+<alt>+j', or a gesture on one: 'double <ctrl>+<alt>+j',
'triple …' or 'hold …' (gestures.py tells them apart).
"""

from __future__ import annotations

import logging
import platform
import re
from collections.abc import Callable
from functools import cache

from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS, Config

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
GESTURES = ("double", "triple", "hold")  # before the keys; none: a single press
GNOME_NAMES = {"<ctrl>": "<Control>", "<alt>": "<Alt>", "<shift>": "<Shift>", "<cmd>": "<Super>"}


Event = Callable[[str], None]  # called with the key combination


def listen(combos: list[str], press: Event, release: Event) -> Callable[[], None]:
    """Report each press and release of the key combinations. Returns a function to stop."""
    if IS_MACOS:
        from jargon import hotkey_macos

        return hotkey_macos.listen(combos, press, release)
    return _listen_pynput(combos, press, release)


def _listen_pynput(combos: list[str], press: Event, release: Event) -> Callable[[], None]:
    """Windows: watch the keys. A combination is down while exactly its keys are held."""
    from pynput.keyboard import HotKey, Listener

    keys = {combo: frozenset(HotKey.parse(combo)) for combo in combos}
    held: set[object] = set()
    down: set[str] = set()
    listener: Listener

    def pressed(key: object) -> None:
        held.add(listener.canonical(key))
        for combo, needed in keys.items():
            if needed == held and combo not in down:  # not again while the key repeats
                down.add(combo)
                press(combo)

    def released(key: object) -> None:
        key = listener.canonical(key)
        held.discard(key)
        for combo in [c for c in down if key in keys[c]]:
            down.discard(combo)
            release(combo)

    listener = Listener(on_press=pressed, on_release=released)
    listener.start()
    return listener.stop


def from_config(config: Config, setting: str) -> str:
    """A hotkey setting in Jargon's form; the default if it can't be used."""
    try:
        return parse(getattr(config, setting))
    except ValueError as e:
        log.error("%s in config.toml: %s Using the default.", setting, e)
        return parse(getattr(Config(), setting))


def split(hotkey: str) -> tuple[str, str]:
    """'double <ctrl>+<alt>+j' -> ('double', '<ctrl>+<alt>+j'); a single press is ''."""
    gesture, _, combo = hotkey.rpartition(" ")
    return gesture, combo


def parse(text: str) -> str:
    """'double ctrl+alt+j' -> 'double <ctrl>+<alt>+j'. Raises ValueError with a readable reason.

    Also takes Jargon's own form, '<ctrl>+<alt>+j'."""
    words = text.strip().lower().split(maxsplit=1)
    if len(words) == 2 and words[0] in GESTURES:
        if words[0] == "hold" and IS_LINUX:
            raise ValueError(
                "GNOME doesn't tell Jargon when keys are let go, so it can't see a hold."
            )
        return f"{words[0]} {_parse_keys(words[1])}"
    return _parse_keys(text)


def _parse_keys(text: str) -> str:
    """'ctrl+alt+j' -> '<ctrl>+<alt>+j'."""
    parts = [p.strip("<>").lower() for p in text.replace(" ", "").split("+") if p.strip("<>")]
    if len(parts) < 2:
        raise ValueError(
            f"Use at least one modifier and a key, e.g. {example()}. Add double, triple or "
            "hold in front for a gesture."
        )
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
    """'double <ctrl>+<alt>+j' -> 'Double Ctrl+Alt+J' ('Ctrl+Option+J' on macOS)."""
    gesture, combo = split(hotkey)
    *mods, key = combo.split("+")
    keys = "+".join([*(NAMES.get(m, m) for m in mods), key.strip("<>").capitalize()])
    return f"{gesture.capitalize()} {keys}" if gesture else keys


def friendly(hotkey: str) -> str:
    """'double <ctrl>+<alt>+j' -> 'double ctrl+alt+j', for typing into the shortcut box, and
    for `jargon key`, which GNOME's shortcuts send (no < or >, which the shell would read)."""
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


@cache
def request_typing_permission() -> None:
    """Ask macOS to list Jargon under the typing permission (once per run).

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
