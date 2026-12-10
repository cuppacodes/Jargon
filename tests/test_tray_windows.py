"""The Windows tray menu, with a stand-in for pystray (which only installs on Windows)."""

import sys
import threading
import types

import pytest

from jargon import hotkey
from jargon.config import Config
from jargon.daemon import State
from jargon.settings import Settings


class Item:
    def __init__(self, text, action, checked=None, enabled=None, default=False):
        self.text, self.action, self.enabled = text, action, enabled

    def label(self):
        return self.text(self) if callable(self.text) else self.text


class Menu:
    SEPARATOR = Item("", None)

    def __init__(self, *items):
        self._items = items

    @property
    def items(self):
        """pystray also takes one function that makes the items each time the menu opens."""
        if len(self._items) == 1 and callable(self._items[0]):
            return tuple(self._items[0]())
        return self._items


class Icon:
    def __init__(self, name, icon, title, menu):
        self.menu = menu

    def update_menu(self):
        pass


@pytest.fixture
def tray(monkeypatch):
    stub = types.SimpleNamespace(MenuItem=Item, Menu=Menu, Icon=Icon)
    monkeypatch.setitem(sys.modules, "pystray", stub)
    monkeypatch.delitem(sys.modules, "jargon.tray_windows", raising=False)
    monkeypatch.setitem(hotkey.NAMES, "<alt>", "Alt")  # as on Windows
    from jargon.tray_windows import Tray

    changes, copied = [], []
    settings = Settings(Config(), lambda config: None, lambda on: None, lambda change: None)
    opened = []
    tray = Tray(
        "<ctrl>+<alt>+j", lambda: None, changes.append, settings, copied.append, opened.append
    )
    tray.copied, tray.opened = copied, opened
    return tray, changes


def labels(tray):
    return [item.label() for item in tray._icon.menu.items]


def test_menu_matches_the_other_systems(tray):
    tray, _ = tray
    assert labels(tray)[:2] == [
        "Ready — press Ctrl+Alt+J to dictate",
        "Start dictation (Ctrl+Alt+J)",
    ]
    assert "Change shortcut…" in labels(tray) and labels(tray)[-1] == "Quit Jargon"
    tray._state = State.TRANSCRIBING
    toggle = tray._icon.menu.items[1]
    assert toggle.enabled(toggle) is False


def test_change_shortcut(tray):
    tray, changes = tray
    told = []
    tray.ask_for_shortcut(
        lambda text: "ctrl+shift+space" if text == "ctrl+alt+j" else None, told.append
    )
    assert changes == ["<ctrl>+<shift>+<space>"]
    assert labels(tray)[1] == "Start dictation (Ctrl+Shift+Space)"

    tray.ask_for_shortcut(lambda text: "ctrl+esc", told.append)  # a key Jargon can't use
    tray.ask_for_shortcut(lambda text: None, told.append)  # cancelled
    assert changes == ["<ctrl>+<shift>+<space>"]
    assert len(told) == 1 and "esc" in told[0]


def test_recent_menu(tray):
    from datetime import datetime

    tray, _ = tray
    recent = next(i for i in tray._icon.menu.items if i.label() == "Recent")
    assert recent.enabled(recent) is False
    tray.show_history([(datetime(2026, 1, 1, 9, 41), "hello there")])
    assert recent.enabled(recent) is True
    [entry] = recent.action.items
    assert entry.label() == "09:41  hello there"
    entry.action()
    assert tray.copied == ["hello there"]


def test_edit_vocabulary(tray):
    tray, _ = tray
    item = next(i for i in tray._icon.menu.items if i.label() == "Edit vocabulary…")
    item.action()
    for thread in threading.enumerate():  # it opens in its own thread
        if thread is not threading.current_thread():
            thread.join(timeout=2)
    assert tray.opened == ["Edit vocabulary…"]
