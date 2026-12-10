import pytest

pytest.importorskip("dbus_fast")  # Linux only

from dbus_fast import Message, Variant

from jargon import tray_linux as tl
from jargon.daemon import State


class Desk:
    """Plays the desktop: sends the tray the requests a top bar would."""

    def __init__(self, types=False):
        self.keys, self.phrase_changes, self.toggles = "Ctrl+Alt+J", [], []
        self.tray = tl.Tray(
            lambda: self.keys,
            on_toggle=lambda: self.toggles.append(1),
            phrase_mode=False,
            on_change_phrase_mode=self.phrase_changes.append,
            types=types,
        )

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
    assert [child.value[0] for child in children] == list(range(1, 8))


def test_menu_follows_the_dictation():
    desk = Desk()
    assert desk.prop(tl.TOGGLE, "label") == "Start dictation (Ctrl+Alt+J)"
    desk.tray._set_state(State.RECORDING)
    assert desk.prop(tl.TOGGLE, "label") == "Stop dictation (Ctrl+Alt+J)"
    desk.tray._set_state(State.TRANSCRIBING)
    assert desk.prop(tl.TOGGLE, "enabled") is False
    desk.tray._set_result(tl.RESULTS["copied"])
    desk.tray._set_state(State.IDLE)
    assert desk.prop(tl.STATUS_LINE, "label") == "Copied — press Ctrl+V to paste"


def test_phrase_mode_checkmark():
    desk = Desk()
    assert desk.prop(tl.PHRASE_MODE, "label") == "Transcribe as I pause"
    assert Desk(types=True).prop(tl.PHRASE_MODE, "label") == "Type as I pause"
    desk.click(tl.PHRASE_MODE)
    assert desk.phrase_changes == [True]
    assert desk.prop(tl.PHRASE_MODE, "toggle-state") == 1


def test_menu_shows_a_shortcut_changed_in_gnome():
    desk = Desk()
    desk.keys = "Super+D"
    desk.call("AboutToShow", "i", [0])
    assert desk.prop(tl.TOGGLE, "label") == "Start dictation (Super+D)"


def test_quit():
    desk = Desk()
    desk.click(tl.QUIT)
    assert desk.tray._quit.is_set()
