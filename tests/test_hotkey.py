import pytest

from jargon.hotkey import describe, describe_windows, friendly, parse


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ctrl+option+j", "<ctrl>+<alt>+j"),
        ("Control + Alt + J", "<ctrl>+<alt>+j"),
        ("cmd+shift+space", "<cmd>+<shift>+<space>"),
        ("ctrl+f5", "<ctrl>+<f5>"),
        ("ctrl+ctrl+k", "<ctrl>+k"),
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


def test_describe_and_friendly_round_trip():
    assert describe("<ctrl>+<alt>+j") == "⌃⌥J"
    assert describe("<cmd>+<shift>+<space>") == "⌘⇧SPACE"
    assert parse(friendly("<cmd>+<shift>+<f5>")) == "<cmd>+<shift>+<f5>"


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


def test_describe_windows():
    assert describe_windows("<ctrl>+<alt>+j") == "Ctrl+Alt+J"
    assert describe_windows("<ctrl>+<shift>+<space>") == "Ctrl+Shift+SPACE"
