import pytest

from jargon import hotkey
from jargon.hotkey import describe, friendly, from_gnome, parse, to_gnome


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ctrl+option+j", "<ctrl>+<alt>+j"),
        ("Control + Alt + J", "<ctrl>+<alt>+j"),
        ("cmd+shift+space", "<cmd>+<shift>+<space>"),
        ("ctrl+f5", "<ctrl>+<f5>"),
        ("ctrl+ctrl+k", "<ctrl>+k"),
        ("double ctrl+alt+j", "double <ctrl>+<alt>+j"),
        ("Triple Ctrl + Alt + J", "triple <ctrl>+<alt>+j"),
        ("triple <ctrl>+<alt>+j", "triple <ctrl>+<alt>+j"),
        ("<cmd>+<space>", "<cmd>+<space>"),
    ],
)
def test_parse(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize(
    ("text", "reason"),
    [("j", "at least one modifier"), ("hyper+j", "Unknown modifier"), ("ctrl+esc", "Unknown key")],
)
def test_parse_rejects(text, reason):
    with pytest.raises(ValueError, match=reason):
        parse(text)


@pytest.mark.parametrize(
    ("system", "names"),
    [
        ("mac", "Ctrl+Option+J Cmd+Shift+Space"),
        ("windows", "Ctrl+Alt+J Win+Shift+Space"),
        ("linux", "Ctrl+Alt+J Super+Shift+Space"),
    ],
)
def test_describe_uses_each_systems_key_names(monkeypatch, system, names):
    monkeypatch.setitem(hotkey.NAMES, "<alt>", "Option" if system == "mac" else "Alt")
    cmd = {"mac": "Cmd", "windows": "Win", "linux": "Super"}[system]
    monkeypatch.setitem(hotkey.NAMES, "<cmd>", cmd)
    shown = [describe("<ctrl>+<alt>+j"), describe("<cmd>+<shift>+<space>")]
    assert " ".join(shown) == names
    assert parse(friendly("<cmd>+<shift>+<f5>")) == "<cmd>+<shift>+<f5>"


def test_describe_named_keys():
    assert describe("<alt>+<f5>").endswith("+F5")
    assert describe("<ctrl>+<shift>+<space>").endswith("+Shift+Space")


@pytest.mark.parametrize(
    ("ours", "gnome"),
    [
        ("<ctrl>+<alt>+j", "<Control><Alt>j"),
        ("<cmd>+<shift>+<space>", "<Super><Shift>space"),
        ("<ctrl>+<f5>", "<Control>F5"),
    ],
)
def test_gnome_round_trip(ours, gnome):
    assert to_gnome(ours) == gnome
    assert from_gnome(gnome) == ours


def test_from_gnome():
    assert from_gnome("<Primary><Shift>k") == "<ctrl>+<shift>+k"
    assert from_gnome("") == ""


@pytest.mark.parametrize(
    ("version", "name"),
    [
        ("27.3", "System & App Protection Override"),
        ("28.0", "System & App Protection Override"),
        ("27.2.1", "Accessibility"),
        ("15.4", "Accessibility"),
        ("", "Accessibility"),
    ],
)
def test_typing_permission_name(monkeypatch, version, name):
    import platform

    from jargon.hotkey import typing_permission

    monkeypatch.setattr(platform, "mac_ver", lambda: (version, ("", "", ""), ""))
    assert typing_permission() == name


def test_gestures_are_named(monkeypatch):
    monkeypatch.setitem(hotkey.NAMES, "<alt>", "Alt")
    monkeypatch.setattr(hotkey, "IS_LINUX", False)
    assert describe("double <ctrl>+<alt>+j") == "Double Ctrl+Alt+J"
    assert friendly("hold <ctrl>+<alt>+<space>") == "hold ctrl+alt+space"
    assert parse(friendly("triple <ctrl>+<alt>+j")) == "triple <ctrl>+<alt>+j"
    assert hotkey.split("<ctrl>+j") == ("", "<ctrl>+j")


def test_linux_cannot_hold(monkeypatch):
    monkeypatch.setattr(hotkey, "IS_LINUX", True)
    with pytest.raises(ValueError, match="let go"):
        parse("hold ctrl+alt+j")
    assert parse("double ctrl+alt+j") == "double <ctrl>+<alt>+j"
