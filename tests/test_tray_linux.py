import pytest

pytest.importorskip("dbus_fast")  # Linux only

from dbus_fast import Message, Variant

from jargon import tray_linux as tl
from jargon.config import Config
from jargon.daemon import State
from jargon.settings import KEYS, Settings

AUTO_TYPE, PHRASE_MODE, HISTORY, START_AT_LOGIN = tl.SETTINGS


class Desk:
    """Plays the desktop: sends the tray the requests a top bar would."""

    def __init__(self):
        self.keys, self.saved, self.toggles, self.copied = "<ctrl>+<alt>+j", {}, [], []
        self.opened = []
        self.tray = tl.Tray(
            lambda: self.keys,
            on_toggle=lambda: self.toggles.append(1),
            on_change_hotkey=self.change,
            on_copy=self.copied.append,
            on_open=self.opened.append,
            settings=Settings(Config(), lambda config: None, lambda on: None, self.saved.update),
        )

    def change(self, hotkey):
        self.keys = hotkey

    def call(self, member, signature="", body=(), interface=tl.MENU, path=tl.MENU_PATH):
        message = Message(
            ":1.1", path, interface, member, signature=signature, body=list(body), serial=1
        )
        message.sender = ":1.2"
        reply = self.tray._handle(message)
        reply._marshall(False)  # the body must match its D-Bus signature
        return reply.body

    def click(self, entry):
        self.call("Event", "isvu", [entry, "clicked", Variant("s", ""), 0])

    def prop(self, entry, name):
        return dict(self.call("GetGroupProperties", "aias", [[entry], []])[0])[entry][name].value


def test_icon_changes_colour_with_state():
    desk = Desk()

    def icon():
        body = ["org.kde.StatusNotifierItem"]
        return desk.call("GetAll", "s", body, tl.PROPERTIES, tl.ITEM_PATH)[0]["IconPixmap"].value

    idle = icon()
    desk.tray._set_state(State.RECORDING)
    assert icon() != idle
    width, height, data = idle[0]
    assert len(data) == width * height * 4


def test_menu_lists_every_entry():
    _, (_, _, children) = Desk().call("GetLayout", "iias", [0, -1, []])
    ids = [child.value[0] for child in children]
    assert len(ids) == len(set(ids)) == 9 + len(KEYS) + len(tl.ui.FILE_ITEMS)


def test_menu_follows_the_dictation():
    desk = Desk()
    assert desk.prop(tl.TOGGLE, "label") == "Start dictation (Ctrl+Alt+J)"
    desk.tray._set_state(State.RECORDING)
    assert desk.prop(tl.TOGGLE, "label") == "Stop dictation (Ctrl+Alt+J)"
    desk.tray._set_state(State.TRANSCRIBING)
    assert desk.prop(tl.TOGGLE, "enabled") is False
    desk.tray._set_result(tl.ui.RESULTS["copied"])
    desk.tray._set_state(State.IDLE)
    assert desk.prop(tl.STATUS_LINE, "label") == "Copied — press Ctrl+V to paste"


def test_setting_checkmarks(monkeypatch):
    desk = Desk()
    monkeypatch.setattr(desk.tray._loop, "run_in_executor", lambda _, job: None)

    def states():
        return [desk.prop(i, "toggle-state") for i in tl.SETTINGS]

    assert states() == [0, 0, 0, 1]
    assert not desk.prop(PHRASE_MODE, "enabled")
    desk.click(AUTO_TYPE)
    assert desk.prop(PHRASE_MODE, "enabled")
    desk.click(PHRASE_MODE)
    desk.click(HISTORY)
    desk.click(START_AT_LOGIN)
    assert states() == [1, 1, 1, 0]
    assert desk.saved == {
        "output": "type",
        "phrase_mode": True,
        "history": True,
        "start_at_login": False,
    }


def test_turning_on_auto_type_explains_what_it_needs(monkeypatch):
    desk, jobs = Desk(), []
    monkeypatch.setattr(desk.tray._loop, "run_in_executor", lambda _, job: jobs.append(job))
    desk.click(AUTO_TYPE)
    desk.click(AUTO_TYPE)  # off again: nothing to explain
    assert jobs == [tl.notify_linux.explain_typing]


def test_menu_shows_a_shortcut_changed_in_gnome():
    desk = Desk()
    desk.keys = "<cmd>+d"
    desk.call("AboutToShow", "i", [0])
    assert desk.prop(tl.TOGGLE, "label") == "Start dictation (Super+D)"


def test_change_shortcut_asks_and_tells_gnome(monkeypatch):
    desk, asked, told = Desk(), [], []
    answers = iter(["ctrl+shift+k", "ctrl+esc", None])
    monkeypatch.setattr(tl.notify_linux, "ask", lambda *a: asked.append(a) or next(answers))
    monkeypatch.setattr(tl.notify_linux, "tell", lambda *a: told.append(a))
    monkeypatch.setattr(desk.tray._loop, "call_soon_threadsafe", lambda job: job())
    desk.tray.ask_for_shortcut()
    assert asked[0] == (tl.ui.ASK_TITLE, tl.ui.ASK_TEXT, "ctrl+alt+j")
    assert desk.keys == "<ctrl>+<shift>+k"
    assert desk.prop(tl.TOGGLE, "label") == "Start dictation (Ctrl+Shift+K)"
    desk.tray.ask_for_shortcut()  # a key Jargon can't use
    assert told[0][0] == tl.ui.REJECTED and desk.keys == "<ctrl>+<shift>+k"
    desk.tray.ask_for_shortcut()  # cancelled
    assert len(told) == 1 and desk.keys == "<ctrl>+<shift>+k"


def test_quit():
    desk = Desk()
    desk.click(tl.QUIT)
    assert desk.tray._quit.is_set()


def test_recent_menu_lists_dictations_and_copies_one(monkeypatch):
    from datetime import datetime

    desk = Desk()
    monkeypatch.setattr(desk.tray._loop, "run_in_executor", lambda _, job, *args: job(*args))
    assert desk.prop(tl.RECENT, "enabled") is False
    desk.tray._set_recent(
        [(datetime(2026, 1, 1, 9, 41), "second"), (datetime(2026, 1, 1, 9, 40), "first")]
    )
    _, (_, _, children) = desk.call("GetLayout", "iias", [0, -1, []])
    recent = next(c.value for c in children if c.value[0] == tl.RECENT)
    assert [k.value[1]["label"].value for k in recent[2]] == ["09:41  second", "09:40  first"]
    assert desk.prop(tl.RECENT, "enabled") is True
    desk.click(tl.FIRST_RECENT + 1)
    assert desk.copied == ["first"]


def test_file_items_open_their_files(monkeypatch):
    desk = Desk()
    monkeypatch.setattr(desk.tray._loop, "run_in_executor", lambda _, job, *args: job(*args))
    [entry] = [i for i, label in tl.FILES.items() if label == tl.ui.EDIT_VOCABULARY]
    assert desk.prop(entry, "label") == "Edit vocabulary…"
    desk.click(entry)
    assert desk.opened == [tl.ui.EDIT_VOCABULARY]
