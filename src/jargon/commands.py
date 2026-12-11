"""Jargon's commands, listed once: what `jargon NAME` sends to the running app, the config key
for its hotkey, and its name in GNOME's keyboard settings. Each style adds one, `style NAME`.

Hotkeys reach the commands in one of three ways, chosen once for the system (binder()).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from jargon import config as cfg

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Command:
    name: str  # sent over the localhost port, as `jargon NAME` does
    help: str
    setting: str  # the config key that holds its hotkey
    gnome_name: str  # in GNOME's keyboard settings
    gnome_folder: str  # its custom keybinding's folder in GNOME's settings


COMMANDS = (  # in this order: the first wins if two have the same hotkey
    Command("toggle", "start or stop dictation", "hotkey", "Jargon dictation", "jargon"),
    Command(
        "again",
        "deliver the latest dictation again (needs history on)",
        "history_hotkey",
        "Jargon: the latest dictation again",
        "jargon-again",
    ),
    Command(
        "note",
        "start or stop dictating to a new note",
        "note_hotkey",
        "Jargon: dictate to a new note",
        "jargon-note",
    ),
)
STYLE = "style "  # then the style's name


def style(name: str) -> str:
    return STYLE + name


class Binder(Protocol):
    """Makes hotkeys run commands. keys: hotkey -> command, e.g. {'<ctrl>+<alt>+e': 'style
    email'}; each call replaces the keys before."""

    def bind(self, keys: dict[str, str], types: bool) -> None: ...
    def stop(self) -> None: ...


class Listener:
    """macOS and Windows: Jargon listens for its hotkeys itself."""

    def __init__(self, run: Callable[[str], None]) -> None:
        self._run = run
        self._stop: Callable[[], None] = lambda: None

    def bind(self, keys: dict[str, str], types: bool) -> None:
        from jargon.hotkey import listen

        self._stop()
        self._stop = listen(
            {key: lambda c=command: self._run(c) for key, command in keys.items()}, types
        )
        log.info("Hotkeys active: %s", ", ".join(keys))

    def stop(self) -> None:
        self._stop()


class GnomeStyles:
    """The Linux app: GNOME's own shortcuts send the commands. Those for toggle, again and note
    are set up once at launch (autosetup) and may be changed in GNOME's settings; those for
    styles follow styles.toml."""

    def __init__(self, port: int) -> None:
        self._port = port

    def bind(self, keys: dict[str, str], types: bool) -> None:
        from jargon import autosetup

        styles = {key: c.removeprefix(STYLE) for key, c in keys.items() if c.startswith(STYLE)}
        autosetup.set_style_shortcuts(self._port, styles)

    def stop(self) -> None:
        pass


class Unbound:
    """`jargon daemon` on Linux: the user binds `jargon toggle` and the rest in their desktop."""

    def bind(self, keys: dict[str, str], types: bool) -> None:
        pass

    def stop(self) -> None:
        pass


def binder(run: Callable[[str], None], port: int, app: bool) -> Binder:
    if not cfg.IS_LINUX:
        return Listener(run)
    return GnomeStyles(port) if app else Unbound()
