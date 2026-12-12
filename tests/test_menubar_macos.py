"""The macOS menu bar draws the shared menu with AppKit (what it shows is tested in test_menu)."""

import sys

import pytest

if sys.platform != "darwin":
    pytest.skip("macOS only", allow_module_level=True)

from fakes import labels, make_menu

from jargon.daemon import State


@pytest.fixture
def menu():
    from jargon.menubar_macos import MenuBar

    menu = make_menu(MenuBar)
    menu.screen._draw()
    return menu


def drawn(ns_menu):
    return [ns_menu.itemAtIndex_(i) for i in range(ns_menu.numberOfItems())]


def test_every_item_is_drawn(menu):
    entries = drawn(menu.screen._ns_menu)
    titles = [str(e.title()) for e in entries if not e.isSeparatorItem()]
    assert titles == labels(menu.view().items) and titles[-2] == "Permissions…"
    assert sum(bool(e.isSeparatorItem()) for e in entries) == 4
    quit_item = entries[-1]
    assert quit_item.keyEquivalent() == "q"
    start_at_login = next(e for e in entries if e.title() == "Start at login")
    assert start_at_login.state() == 0  # off until ticked


def test_choosing_runs_the_item(menu):
    ns_menu = menu.screen._ns_menu
    [index] = [i for i, e in enumerate(drawn(ns_menu)) if e.title() == "Edit vocabulary…"]
    ns_menu.performActionForItemAtIndex_(index)  # as a click: AppKit sends the item's action
    assert menu.service.calls == ["vocabulary"]


def test_redraw_follows_the_state(menu):
    menu.service.daemon.state = State.TRANSCRIBING
    menu.changed()
    menu.screen._draw()  # what redraw() does on the main thread
    toggle = drawn(menu.screen._ns_menu)[1]
    assert not toggle.isEnabled()


def test_recent_is_a_submenu(menu):
    from datetime import datetime

    menu.service.history.add("hello there", datetime(2026, 1, 1, 9, 41))
    menu.screen._draw()
    recent = next(e for e in drawn(menu.screen._ns_menu) if e.title() == "Recent")
    [entry] = drawn(recent.submenu())
    assert entry.title() == "09:41  hello there"
    menu.screen.choose(entry.tag())
    assert menu.service.calls == [("copy", "hello there")]
