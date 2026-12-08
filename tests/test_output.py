import pytest

from jargon import output


def test_type_mode_appends_space(monkeypatch):
    typed = []
    monkeypatch.setattr(output, "type_text", typed.append)
    output.make_output("type")("hello")
    assert typed == ["hello "]


def test_clipboard_mode_copies_text_unchanged():
    assert output.make_output("clipboard") is output.copy_to_clipboard


def test_missing_tool_raises(monkeypatch):
    monkeypatch.setattr(output.shutil, "which", lambda _: None)
    with pytest.raises(output.OutputError, match="not installed"):
        output._run(["wl-copy"], b"x")
