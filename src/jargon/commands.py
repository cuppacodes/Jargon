"""Jargon's commands, listed once: what `jargon NAME` sends to the running app, and the config
key for its hotkey. Each style adds one, `style NAME`.

Hotkeys reach the commands through gestures.Gestures, which hears the key combinations in one
of three ways, chosen once for the system (binder()).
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
    gnome_folder: str = ""  # its GNOME shortcut's folder before gestures (autosetup imports it)


COMMANDS = (  # in this order: the first wins if two have the same hotkey
    Command("toggle", "start or stop dictation", "hotkey", "jargon"),
    Command(
        "again",
        "deliver the latest dictation again (needs history on)",
        "history_hotkey",
        "jargon-again",
    ),
    Command(
        "note",
        "start or stop dictating to a new note",
        "note_hotkey",
        "jargon-note",
    ),
    Command("read", "read the selection aloud, or stop reading", "read_hotkey"),
)
STYLE = "style "  # then the style's name


def style(name: str) -> str:
    return STYLE + name


KEY = "key "  # then a key combination, e.g. `key ctrl+alt+j`: what GNOME's shortcuts send

Event = Callable[[str], None]  # called with a key combination, e.g. '<ctrl>+<alt>+j'


class Binder(Protocol):
    """Reports presses (and releases, where the system says) of key combinations; each call
    replaces the combinations before."""

    releases: bool

    def bind(self, combos: list[str], press: Event, release: Event, types: bool) -> None: ...
    def stop(self) -> None: ...


class Listener:
    """macOS and Windows: Jargon listens for the keys itself."""

    releases = True

    def __init__(self) -> None:
        self._stop: Callable[[], None] = lambda: None

    def bind(self, combos: list[str], press: Event, release: Event, types: bool) -> None:
        from jargon.hotkey import listen

        self._stop()
        self._stop = listen(combos, press, release, types)
        log.info("Hotkeys active: %s", ", ".join(combos))

    def stop(self) -> None:
        self._stop()


class GnomeKeys:
    """The Linux app: one GNOME shortcut per key combination sends `key COMBO` to the port,
    which presses it (GNOME doesn't say when keys are let go)."""

    releases = False

    def __init__(self, port: int) -> None:
        self._port = port

    def bind(self, combos: list[str], press: Event, release: Event, types: bool) -> None:
        from jargon import autosetup

        autosetup.set_shortcuts(self._port, combos)

    def stop(self) -> None:
        pass


class Unbound:
    """`jargon daemon` on Linux: the user binds `jargon toggle` (or `jargon key ctrl+alt+j`,
    for gestures) in their desktop."""

    releases = False

    def bind(self, combos: list[str], press: Event, release: Event, types: bool) -> None:
        pass

    def stop(self) -> None:
        pass


def binder(port: int, app: bool) -> Binder:
    if not cfg.IS_LINUX:
        return Listener()
    return GnomeKeys(port) if app else Unbound()
