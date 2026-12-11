"""The on/off settings every menu shows. Changing one applies it at once and saves it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace

from jargon import config as cfg

log = logging.getLogger(__name__)

AUTO_TYPE, PHRASE_MODE, HISTORY, START_AT_LOGIN = KEYS = (
    "auto_type",
    "phrase_mode",
    "history",
    "start_at_login",
)
ONLY_MY_VOICE = "only_my_voice"  # in the Voice filter submenu, not with the others
INSIGHTS = "insights"  # in the Insights submenu
FASTER_REWRITER = "faster_rewriter"  # with the rewriters' download items
READ_VOICE, READ_SPEED = "read_voice", "read_speed"  # chosen in the Read aloud submenu
LABELS = {
    FASTER_REWRITER: "Use the faster rewriter",
    ONLY_MY_VOICE: "Hear only my voice",
    AUTO_TYPE: "Type for me",
    PHRASE_MODE: "Type as I pause (may be less accurate)",
    HISTORY: "Keep recent dictations",
    INSIGHTS: "Keep insights",
    START_AT_LOGIN: "Start at login",
}


@dataclass
class Settings:
    config: cfg.Config
    apply: Callable[[cfg.Config], None]  # how the next dictation is delivered, and history
    set_start_at_login: Callable[[bool], None]  # raises if the system refuses
    save: Callable[[dict[str, str | int | float | bool]], None] = cfg.save

    def is_on(self, key: str) -> bool:
        config = self.config
        return {
            AUTO_TYPE: config.types,
            PHRASE_MODE: config.types_phrases,
            HISTORY: config.history,
            INSIGHTS: config.insights,
            START_AT_LOGIN: config.start_at_login,
            ONLY_MY_VOICE: config.only_my_voice,
            FASTER_REWRITER: config.faster_rewriter,
        }[key]

    def is_available(self, key: str) -> bool:
        return key != PHRASE_MODE or self.config.types

    def choose(self, key: str, value: str | float) -> None:
        """A setting with a few values, like the read-aloud voice and speed."""
        self.config = replace(self.config, **{key: value})
        self.apply(self.config)
        self.save({key: value})

    def flip(self, key: str) -> None:
        if not self.is_available(key):
            return
        on = not self.is_on(key)
        if key == START_AT_LOGIN:
            try:
                self.set_start_at_login(on)
            except Exception:
                log.exception("Could not change start at login")
                return
        change = {"output": "type" if on else "clipboard"} if key == AUTO_TYPE else {key: on}
        self.config = replace(self.config, **change)
        if key != START_AT_LOGIN:
            self.apply(self.config)
        self.save(change)
