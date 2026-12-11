"""The menu-bar/tray menu, described once. macOS, Linux and Windows each draw this list of
items in their own way (a Screen), so the three menus can't drift apart."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from jargon import downloads, speaker, ui, voice
from jargon.daemon import State
from jargon.hotkey import describe, friendly, parse
from jargon.output import Delivered
from jargon.settings import (
    AUTO_TYPE,
    FASTER_REWRITER,
    INSIGHTS,
    KEYS,
    LABELS,
    ONLY_MY_VOICE,
    READ_SPEED,
    READ_VOICE,
    Settings,
)

if TYPE_CHECKING:
    from jargon.service import Service

log = logging.getLogger(__name__)

DEFAULT_HOTKEY = "<ctrl>+<alt>+j"


@dataclass(frozen=True)
class Item:
    """One line of the menu. Without run, it can't be chosen (like the status line)."""

    label: str = ""
    run: Callable[[], None] | None = None
    enabled: bool = True
    checked: bool | None = None  # a setting, with or without its checkmark
    children: tuple[Item, ...] | None = None  # a submenu (Recent), which may be empty
    line: bool = False  # a separator
    key: str = ""  # macOS: the key that chooses it with Cmd ("q" for Quit)
    default: bool = False  # Windows: what clicking the icon itself does


LINE = Item(line=True)


@dataclass(frozen=True)
class View:
    """The menu as it is now."""

    state: State
    status: str  # the first line, also the icon's tooltip on Windows
    shortcut: str  # e.g. "Ctrl+Alt+J", or "" if there is none
    typing: bool  # "Type for me" is on
    items: tuple[Item, ...]


class Screen(Protocol):
    """How one system shows the menu and its boxes. Made with the Menu, whose view() it draws;
    it runs an item's `run` when it is chosen."""

    asks_permission: bool  # the menu has "Permissions…" (only macOS needs one)

    def redraw(self) -> None: ...  # any thread
    def post(self, job: Callable[..., None], *args: object) -> None: ...  # on its own thread
    def inform(self, title: str, text: str) -> None: ...
    def confirm(self, title: str, text: str, yes: str) -> bool: ...
    def ask(self, title: str, text: str, value: str) -> str | None: ...  # None: cancelled
    def tell(self, title: str, text: str) -> None: ...  # something went wrong
    def explain_typing(self, always: bool) -> None: ...  # what typing needs, if anything
    def run(self) -> None: ...  # until Quit
    def quit(self) -> None: ...


class Menu:
    """What every menu shows and what its items do. The service talks to it (service.Menu)."""

    def __init__(
        self,
        service: Service,
        settings: Settings,
        hotkey: Callable[[], str],
        change_hotkey: Callable[[str], None],
        screen: Callable[[Menu], Screen],
    ) -> None:
        """hotkey: reads the dictate shortcut, e.g. '<ctrl>+<alt>+j' or 'double <ctrl>+<alt>+j'.

        change_hotkey: sets a new one; raises if it can't be used.
        """
        self._service, self._settings = service, settings
        self._change_hotkey = change_hotkey
        self._hotkey = hotkey()
        self._state, self._style, self._result = State.IDLE, "", ""
        self._recent: list = []
        self.screen = screen(self)

    # What the service shows and asks (any thread).

    def show(self, state: State, style: str) -> None:
        self._state, self._style = state, style
        if state is not State.IDLE:
            self._result = ""
        self.screen.redraw()

    def show_result(self, how: Delivered | str) -> None:
        self._result = ui.result(how)
        self.screen.redraw()

    def show_history(self, entries: list) -> None:
        """entries: (time, text) pairs, newest first."""
        self._recent = list(entries)
        self.screen.redraw()

    def refresh(self) -> None:
        self.screen.redraw()

    def inform(self, title: str, text: str) -> None:
        self.screen.inform(title, text)

    def confirm(self, title: str, text: str, yes: str) -> bool:
        return self.screen.confirm(title, text, yes)

    def call_on_main(self, job: Callable[..., None], *args: object) -> None:
        self.screen.post(job, *args)

    def run(self) -> None:
        self.screen.run()

    # What the menu shows.

    def view(self) -> View:
        service, settings = self._service, self._settings
        shortcut = describe(self._hotkey) if self._hotkey else ""
        status = ui.status(self._state, self._result, shortcut, self._style)
        recent = tuple(
            Item(ui.recent_label(when, text), lambda text=text: service.copy(text))
            for when, text in self._recent
        )
        items = (
            Item(status, enabled=False),
            Item(
                ui.toggle_label(self._state, shortcut),
                lambda: service.toggle(),
                enabled=self._state in (State.IDLE, State.RECORDING),
                default=True,
            ),
            LINE,
            Item(ui.RECENT, enabled=bool(recent), children=recent),
            LINE,
            *(
                Item(
                    LABELS[key],
                    lambda key=key: self.flip(key),
                    enabled=settings.is_available(key),
                    checked=settings.is_on(key),
                )
                for key in KEYS
            ),
            Item(ui.VOICE_FILTER, children=self._voice_filter()),
            Item(ui.READ_ALOUD, children=self._read_aloud()),
            Item(ui.INSIGHTS, children=self._insights()),
            LINE,
            Item(ui.CUSTOM_INSTRUCTIONS, service.edit_styles),
            Item(ui.EDIT_STYLES, service.edit_styles),
            Item(ui.EDIT_VOCABULARY, service.edit_vocabulary),
            Item(ui.OPEN_NOTES, service.open_notes),
            *(self._download(model.key) for model in downloads.OPTIONAL),
            Item(
                LABELS[FASTER_REWRITER],
                lambda: self.flip(FASTER_REWRITER),
                enabled=downloads.SMALL.installed() and downloads.LARGE.installed(),
                checked=self._settings.is_on(FASTER_REWRITER),
            ),
            Item(ui.CHANGE_SHORTCUT, self.change_shortcut),
            *(
                [Item(ui.PERMISSIONS, lambda: self.screen.explain_typing(always=True))]
                if self.screen.asks_permission
                else []
            ),
            LINE,
            Item(ui.QUIT, lambda: self.screen.quit(), key="q"),
        )
        return View(self._state, status, shortcut, settings.config.types, items)

    def _insights(self) -> tuple[Item, ...]:
        on = self._settings.is_on(INSIGHTS)
        return (
            Item(LABELS[INSIGHTS], lambda: self.flip(INSIGHTS), checked=on),
            Item(ui.SHOW_INSIGHTS, self._service.show_insights, enabled=on),
            Item(ui.RESET_INSIGHTS, self.reset_insights),
        )

    def reset_insights(self) -> None:
        if self.screen.confirm(ui.RESET_INSIGHTS.rstrip("…"), ui.RESET_INSIGHTS_TEXT, "Delete"):
            self._service.reset_insights()

    def _voice_filter(self) -> tuple[Item, ...]:
        installed, voiceprint = downloads.VOICE.installed(), voice.load()
        known = voiceprint is not None
        return (
            Item(
                LABELS[ONLY_MY_VOICE],
                lambda: self.flip(ONLY_MY_VOICE),
                enabled=installed and known,
                checked=self._settings.is_on(ONLY_MY_VOICE),
            ),
            *([Item(ui.learned(voiceprint.learned_seconds()), enabled=False)] if known else []),
            Item(ui.LEARN_AGAIN if known else ui.LEARN_VOICE, self.learn_voice, enabled=installed),
            Item(ui.FORGET_VOICE, self.forget_voice, enabled=known),
            self._download(downloads.VOICE.key),
        )

    def _read_aloud(self) -> tuple[Item, ...]:
        installed, reading = downloads.READER.installed(), self._service.reader.reading
        shortcut = describe(self._service.hotkeys["read"])
        return (
            Item(
                ui.read_label(reading, shortcut),
                self._service.read,
                enabled=installed or reading,
            ),
            *(
                Item(
                    ui.VOICE_NAMES[name],
                    lambda name=name: self.choose_voice(name),
                    enabled=installed,
                    checked=self._settings.config.read_voice == name,
                )
                for name in speaker.VOICES
            ),
            LINE,
            *(
                Item(
                    ui.speed_label(speed),
                    lambda speed=speed: self.choose_speed(speed),
                    enabled=installed,
                    checked=self._settings.config.read_speed == speed,
                )
                for speed in ui.SPEEDS
            ),
            LINE,
            self._download(downloads.READER.key),
        )

    def _download(self, key: str) -> Item:
        label, enabled = self._service.model_item(key)
        return Item(label, lambda: self._service.download(key), enabled=enabled)

    # What its items do (on the screen's own thread, or one it starts for them).

    def flip(self, key: str) -> None:
        self._settings.flip(key)
        self.screen.redraw()
        if key == AUTO_TYPE and self._settings.is_on(key):
            self.screen.explain_typing(always=False)

    def choose_voice(self, name: str) -> None:
        self._settings.choose(READ_VOICE, name)
        self.screen.redraw()

    def choose_speed(self, speed: float) -> None:
        """From the next reading."""
        self._settings.choose(READ_SPEED, speed)
        self.screen.redraw()

    def learn_voice(self) -> None:
        """Record while the passage is shown, until Done; then make the voiceprint from it."""
        if self._state is not State.IDLE:
            return
        stop = self._service.record_voice()
        try:
            done = self.screen.confirm(ui.LEARN_TITLE, ui.LEARN_TEXT, ui.LEARN_DONE)
        finally:
            audio = stop()
        if not done:
            return
        try:
            self._service.learn_voice(audio)
        except ValueError:
            self.screen.tell(*ui.TOO_LITTLE)
            return
        if not self._settings.is_on(ONLY_MY_VOICE):
            self._settings.flip(ONLY_MY_VOICE)
        self.screen.redraw()
        self.screen.inform(*ui.LEARNED)

    def forget_voice(self) -> None:
        if self.screen.confirm(ui.FORGET_TITLE, ui.FORGET_TEXT, ui.FORGET_VOICE):
            self._service.forget_voice()
            if self._settings.is_on(ONLY_MY_VOICE):
                self._settings.flip(ONLY_MY_VOICE)
            self.screen.redraw()

    def change_shortcut(self) -> None:
        current = friendly(self._hotkey or DEFAULT_HOTKEY)
        answer = self.screen.ask(ui.ASK_TITLE, ui.ASK_TEXT, current)
        if answer is None:
            return
        try:
            hotkey = parse(answer)
            self._change_hotkey(hotkey)
        except Exception as e:  # a key Jargon can't use, or the system refused it
            self.screen.tell(ui.REJECTED, str(e))
            return
        self._hotkey = hotkey
        self.screen.redraw()
