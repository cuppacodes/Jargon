"""The Windows tray draws the shared menu with pystray (what it shows is tested in test_menu).
pystray only installs on Windows, so a stand-in plays it here."""

import sys
import threading
import types

import pytest
from fakes import labels, make_menu

from jargon.daemon import State


class Item:
    def __init__(self, text, action, checked=None, enabled=True, default=False):
        self.text, self.action, self.checked = text, action, checked
        self.enabled, self.default = enabled, default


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
        self.icon, self.title, self.menu, self.updates = icon, title, menu, 0

    def update_menu(self):
        self.updates += 1

    def stop(self):
        self.stopped = True


@pytest.fixture
def menu(monkeypatch):
    stub = types.SimpleNamespace(MenuItem=Item, Menu=Menu, Icon=Icon)
    monkeypatch.setitem(sys.modules, "pystray", stub)
    monkeypatch.delitem(sys.modules, "jargon.tray_windows", raising=False)
    from jargon.tray_windows import Tray

    return make_menu(Tray)


def items(menu):
    return menu.screen._icon.menu.items


def finish_threads():
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.name != "MainThread":
            thread.join(timeout=2)


def test_every_item_is_drawn(menu):
    drawn = [item.text for item in items(menu) if item is not Menu.SEPARATOR]
    assert drawn == labels(menu.view().items)
    assert sum(item is Menu.SEPARATOR for item in items(menu)) == 4
    toggle = items(menu)[1]
    assert toggle.default and toggle.enabled
    auto_type = next(i for i in items(menu) if i.text == "Type for me")
    assert auto_type.checked(auto_type) is False


def test_redraw_shows_the_state(menu):
    menu.service.daemon.state = State.TRANSCRIBING
    menu.changed()
    icon = menu.screen._icon
    assert icon.title == "Jargon — Transcribing…" and icon.updates == 1
    assert items(menu)[1].enabled is False


def test_choosing_runs_the_item_in_its_own_thread(menu):
    next(i for i in items(menu) if i.text == "Edit vocabulary…").action()
    finish_threads()
    assert menu.service.calls == ["vocabulary"]


def test_recent_is_a_submenu(menu):
    from datetime import datetime

    menu.service.history.add("hello there", datetime(2026, 1, 1, 9, 41))
    recent = next(i for i in items(menu) if i.text == "Recent")
    [entry] = recent.action.items
    assert entry.text == "09:41  hello there"
    entry.action()
    finish_threads()
    assert menu.service.calls == [("copy", "hello there")]


def test_quit(menu):
    next(i for i in items(menu) if i.text == "Quit Jargon").action()
    finish_threads()
    assert menu.screen._icon.stopped


def test_one_shortcut_box_at_a_time(menu, monkeypatch):
    from jargon import tray_windows

    monkeypatch.setattr(tray_windows, "_ask", lambda title, text, value: "ctrl+shift+k")
    menu.screen._asking.acquire()  # a box is already open
    assert menu.screen.ask("Change shortcut", "", "ctrl+alt+j") is None
    menu.screen._asking.release()
    assert menu.screen.ask("Change shortcut", "", "ctrl+alt+j") == "ctrl+shift+k"
