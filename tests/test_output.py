import pytest

from jargon import output
from jargon.output import Delivered


def test_type_mode_appends_space(monkeypatch):
    typed = []
    monkeypatch.setattr(output, "type_text", lambda text: typed.append(text) or Delivered.TYPED)
    assert output.make_output("type")("hello") == "typed"
    assert typed == ["hello "]


def test_clipboard_mode_copies_text_unchanged(monkeypatch):
    copied = []
    monkeypatch.setattr(output, "copy_to_clipboard", copied.append)
    assert output.make_output("clipboard")("hello") == "copied"
    assert copied == ["hello"]


def test_missing_tool_raises(monkeypatch):
    monkeypatch.setattr(output.shutil, "which", lambda _: None)
    with pytest.raises(output.OutputError, match="not installed"):
        output._run(["wl-copy"], b"x")


@pytest.mark.parametrize(
    ("windows", "macos", "linux", "tool"),
    [(True, False, False, "clip"), (False, True, False, "pbcopy"), (False, False, True, "wl-copy")],
)
def test_clipboard_tool_per_platform(monkeypatch, windows, macos, linux, tool):
    calls = []
    monkeypatch.setattr(output, "IS_WINDOWS", windows)
    monkeypatch.setattr(output, "IS_MACOS", macos)
    monkeypatch.setattr(output, "IS_LINUX", linux)
    monkeypatch.setattr(output, "_run", lambda cmd, data=None: calls.append(cmd[0]))
    output.copy_to_clipboard("hi")
    assert calls == [tool]


def test_linux_types_with_ydotool(monkeypatch):
    calls = []
    monkeypatch.setattr(output, "IS_LINUX", True)
    monkeypatch.setattr(output, "_run", lambda cmd, data=None: calls.append(cmd))
    output.type_text("hi")
    assert calls == [["ydotool", "type", "--", "hi"]]


def test_macos_without_permission_falls_back_to_clipboard(monkeypatch):
    copied = []
    monkeypatch.setattr(output, "IS_LINUX", False)
    monkeypatch.setattr(output, "IS_MACOS", True)
    monkeypatch.setattr(output, "may_type", lambda: False)
    monkeypatch.setattr(output, "copy_to_clipboard", copied.append)
    assert output.type_text("hello ") == "copied"
    assert copied == ["hello"]


def test_linux_without_ydotool_falls_back_to_clipboard(monkeypatch):
    copied = []
    monkeypatch.setattr(output, "IS_LINUX", True)
    monkeypatch.setattr(output.shutil, "which", lambda _: None)
    monkeypatch.setattr(output, "copy_to_clipboard", copied.append)
    assert output.type_text("hello ") == "copied"
    assert copied == ["hello"]
