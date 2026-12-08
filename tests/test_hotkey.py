import pytest

from jargon.hotkey import describe, friendly, parse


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
