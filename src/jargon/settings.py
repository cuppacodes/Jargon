"""The settings every menu shows. Changing one applies it at once and saves it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace

from jargon import config as cfg
from jargon import downloads, voice

log = logging.getLogger(__name__)


def _always(config: cfg.Config) -> bool:
    return True


@dataclass(frozen=True)
class Toggle:
    """An on/off setting: how it is read from the config, and the change that sets it."""

    label: str
    read: Callable[[cfg.Config], bool]
    write: Callable[[bool], dict[str, str | bool]]
    available: Callable[[cfg.Config], bool] = _always  # else greyed out


def _plain(name: str, label: str, available: Callable[[cfg.Config], bool] = _always) -> Toggle:
    """A setting that is a config key of its own."""
    return Toggle(label, lambda config: getattr(config, name), lambda on: {name: on}, available)


AUTO_TYPE, PHRASE_MODE, HISTORY, START_AT_LOGIN = KEYS = (  # the menu's own, in this order
    "auto_type",
    "phrase_mode",
    "history",
    "start_at_login",
)
ONLY_MY_VOICE = "only_my_voice"  # in the Voice filter submenu
INSIGHTS = "insights"  # in the Insights submenu
FASTER_REWRITER = "faster_rewriter"  # with the rewriters' download items
READ_VOICE, READ_SPEED = "read_voice", "read_speed"  # chosen in the Read aloud submenu
TOGGLES = {
    AUTO_TYPE: Toggle(
        "Type for me",
        lambda config: config.types,
        lambda on: {"output": "type" if on else "clipboard"},
    ),
    PHRASE_MODE: Toggle(
        "Type as I pause (may be less accurate)",
        lambda config: config.types_phrases,
        lambda on: {"phrase_mode": on},
        lambda config: config.types,  # kept while typing is off, and back with it
    ),
    HISTORY: _plain("history", "Keep recent dictations"),
    START_AT_LOGIN: _plain("start_at_login", "Start at login"),
    ONLY_MY_VOICE: _plain(
        "only_my_voice",
        "Hear only my voice",
        available=lambda config: downloads.VOICE.installed() and voice.load() is not None,
    ),
    INSIGHTS: _plain("insights", "Keep insights"),
    FASTER_REWRITER: _plain(
        "faster_rewriter",
        "Use the faster rewriter",
        available=lambda config: downloads.SMALL.installed() and downloads.LARGE.installed(),
    ),
}


@dataclass
class Settings:
    config: cfg.Config
    apply: Callable[[cfg.Config], None]  # how the next dictation is delivered, and history
    set_start_at_login: Callable[[bool], None]  # raises if the system refuses
    save: Callable[[dict[str, str | int | float | bool]], None] = cfg.save

    def is_on(self, key: str) -> bool:
        return TOGGLES[key].read(self.config)

    def is_available(self, key: str) -> bool:
        return TOGGLES[key].available(self.config)

    def flip(self, key: str) -> None:
        """What choosing it in the menu does; nothing while it is greyed out."""
        if self.is_available(key):
            self.set(key, not self.is_on(key))

    def set(self, key: str, on: bool) -> None:
        if self.is_on(key) == on:
            return
        if key == START_AT_LOGIN:  # the one the system must agree to first
            try:
                self.set_start_at_login(on)
            except Exception:
                log.exception("Could not change start at login")
                return
        self._change(TOGGLES[key].write(on))

    def choose(self, key: str, value: str | float) -> None:
        """A setting with a few values, like the read-aloud voice and speed."""
        self._change({key: value})

    def _change(self, change: dict[str, str | int | float | bool]) -> None:
        self.config = replace(self.config, **change)
        self.apply(self.config)
        self.save(change)
