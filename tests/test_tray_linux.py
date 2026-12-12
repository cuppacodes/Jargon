"""The Linux tray draws the shared menu over D-Bus (what it shows is tested in test_menu)."""

import pytest

pytest.importorskip("dbus_fast")  # Linux only

from datetime import datetime

from dbus_fast import Message, Variant
from fakes import labels, make_menu

from jargon import tray_linux as tl
from jargon.daemon import State


def show(menu, state):
    """The dictation reaching `state`, as the service tells the menu."""
    menu.service.daemon.state = state
    menu.changed()


class Desk:
    """Plays the desktop: sends the tray the requests a top bar would."""

    def __init__(self, monkeypatch):
        self.menu = make_menu(tl.Tray)
        self.tray = self.menu.screen
        self.sent = []
        # No event loop or bus here: run things at once, and keep the signals sent.
        monkeypatch.setattr(self.tray._loop, "run_in_executor", lambda _, job: job())
        monkeypatch.setattr(self.tray._loop, "call_soon_threadsafe", lambda job: job())
        monkeypatch.setattr(self.tray, "_emit", lambda *signal: self.sent.append(signal[2]))

    def call(self, member, signature="", body=(), interface=tl.MENU, path=tl.MENU_PATH):
        message = Message(
            ":1.1", path, interface, member, signature=signature, body=list(body), serial=1
        )
        message.sender = ":1.2"
        reply = self.tray._handle(message)
        reply._marshall(False)  # the body must match its D-Bus signature
        return reply.body

    def layout(self):
        _, (_, _, children) = self.call("GetLayout", "iias", [0, -1, []])
        return [child.value for child in children]

    def click(self, entry):
        self.call("Event", "isvu", [entry, "clicked", Variant("s", ""), 0])

    def entry(self, label):
        entries = self.layout()
        [found] = [
            i for i, props, _ in entries if "label" in props and props["label"].value == label
        ]
        return found

    def prop(self, entry, name):
        return dict(self.call("GetGroupProperties", "aias", [[entry], []])[0])[entry][name].value


@pytest.fixture
def desk(monkeypatch):
    return Desk(monkeypatch)


def test_icon_changes_colour_with_state(desk):
    def icon():
        body = ["org.kde.StatusNotifierItem"]
        return desk.call("GetAll", "s", body, tl.PROPERTIES, tl.ITEM_PATH)[0]["IconPixmap"].value

    idle = icon()
    show(desk.menu, State.RECORDING)
    assert icon() != idle and "NewIcon" in desk.sent
    width, height, data = idle[0]
    assert len(data) == width * height * 4


def test_every_item_is_an_entry(desk):
    entries = desk.layout()
    view = desk.menu.view().items
    assert [i for i, _, _ in entries] == list(range(1, len(view) + 1))
    shown = [props["label"].value for _, props, _ in entries if "label" in props]
    assert shown == labels(view)
    lines = [props for _, props, _ in entries if "type" in props]
    assert len(lines) == 4 and all(p["type"].value == "separator" for p in lines)


def test_entries_show_state_and_checkmarks(desk):
    toggle = desk.entry(desk.menu.view().items[1].label)
    assert desk.prop(toggle, "enabled") is True
    show(desk.menu, State.RECORDING)  # the first redraw sends the whole layout
    show(desk.menu, State.TRANSCRIBING)  # the same entries: only what changed in them
    assert desk.prop(toggle, "enabled") is False
    assert desk.sent[-2:] == ["NewIcon", "ItemsPropertiesUpdated"]
    auto_type = desk.entry("Type for me")
    assert desk.prop(auto_type, "toggle-type") == "checkmark"
    assert desk.prop(auto_type, "toggle-state") == 0
    desk.click(auto_type)
    assert desk.prop(auto_type, "toggle-state") == 1


def test_clicking_runs_the_item_but_not_a_disabled_one(desk, monkeypatch):
    desk.click(desk.entry("Edit vocabulary…"))
    show(desk.menu, State.TRANSCRIBING)
    desk.click(2)  # the toggle, now greyed out
    assert desk.menu.service.calls == ["vocabulary"]


def test_recent_is_a_submenu(desk):
    recent = desk.entry("Recent")
    assert desk.prop(recent, "children-display") == "submenu"
    desk.menu.service.history.add("first", datetime(2026, 1, 1, 9, 40))
    desk.menu.service.history.add("second", datetime(2026, 1, 1, 9, 41))
    desk.menu.changed()
    assert desk.sent[-1] == "LayoutUpdated"  # the desktop reads the menu again
    [kids] = [kids for i, _, kids in desk.layout() if i == recent]
    assert [k.value[1]["label"].value for k in kids] == ["09:41  second", "09:40  first"]
    assert [k.value[0] for k in kids] == [tl.FIRST_CHILD, tl.FIRST_CHILD + 1]
    desk.click(tl.FIRST_CHILD + 1)
    assert desk.menu.service.calls == [("copy", "first")]


def test_opening_the_menu_is_answered(desk):
    desk.call("AboutToShow", "i", [0])  # GNOME asks before it shows the menu
    assert desk.prop(2, "label") == "Start dictation (Ctrl+Alt+J)"


def test_quit(desk):
    desk.click(desk.entry("Quit Jargon"))
    assert desk.tray._quit.is_set()
