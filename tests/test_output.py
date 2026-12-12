import sys

import pytest

from jargon import clipboard, output
from jargon.output import Delivered


def test_type_mode_appends_space(monkeypatch):
    typed = []
    monkeypatch.setattr(output, "type_text", lambda text: typed.append(text) or Delivered.TYPED)
    assert output.make_output("type")("hello") == "typed"
    assert typed == ["hello "]


def test_clipboard_mode_copies_text_unchanged(monkeypatch):
    copied = []
    monkeypatch.setattr(clipboard, "copy", copied.append)
    assert output.make_output("clipboard")("hello") == "copied"
    assert copied == ["hello"]


def test_missing_tool_raises(monkeypatch):
    monkeypatch.setattr(output.shutil, "which", lambda _: None)
    with pytest.raises(output.OutputError, match="not installed"):
        output._run(["ydotool"])


def test_linux_types_with_ydotool(monkeypatch):
    calls = []
    monkeypatch.setattr(output, "IS_LINUX", True)
    monkeypatch.setattr(output, "_run", calls.append)
    output.type_text("hi")
    assert calls == [["ydotool", "type", "--", "hi"]]


def test_macos_without_permission_falls_back_to_clipboard(monkeypatch):
    copied = []
    monkeypatch.setattr(output, "IS_LINUX", False)
    monkeypatch.setattr(output, "IS_MACOS", True)
    monkeypatch.setattr(output, "may_type", lambda: False)
    monkeypatch.setattr(clipboard, "copy", copied.append)
    assert output.type_text("hello ") == "copied"
    assert copied == ["hello"]


def _windows(monkeypatch, let_go):
    typed, copied = [], []
    monkeypatch.setattr(output, "IS_LINUX", False)
    monkeypatch.setattr(output, "IS_MACOS", False)
    monkeypatch.setattr(output, "IS_WINDOWS", True)
    monkeypatch.setattr(output, "_modifiers_let_go", lambda: let_go)
    monkeypatch.setattr(output, "keyboard", lambda: type("K", (), {"type": typed.append})())
    monkeypatch.setattr(clipboard, "copy", copied.append)
    return typed, copied


def test_windows_types_once_modifiers_are_let_go(monkeypatch):
    typed, copied = _windows(monkeypatch, let_go=True)
    assert output.type_text("hello ") == "typed"
    assert (typed, copied) == (["hello "], [])


def test_windows_copies_if_modifiers_stay_held(monkeypatch):
    """Typing with Ctrl+Alt held would turn every letter into a shortcut."""
    typed, copied = _windows(monkeypatch, let_go=False)
    assert output.type_text("hello ") == "copied"
    assert (typed, copied) == ([], ["hello"])


@pytest.mark.skipif(sys.platform != "win32", reason="Windows key state")
def test_modifiers_let_go_waits_for_release(monkeypatch):
    import ctypes

    states = iter([0x8000, 0x8000, 0, 0, 0, 0, 0, 0, 0, 0, 0])  # Shift held twice, then let go
    user32 = type("U", (), {"GetAsyncKeyState": staticmethod(lambda vk: next(states))})
    monkeypatch.setattr(ctypes, "windll", type("W", (), {"user32": user32}))
    assert output._modifiers_let_go(timeout=1)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows key state")
def test_modifiers_let_go_gives_up(monkeypatch):
    import ctypes

    user32 = type("U", (), {"GetAsyncKeyState": staticmethod(lambda vk: 0x8000)})
    monkeypatch.setattr(ctypes, "windll", type("W", (), {"user32": user32}))
    assert not output._modifiers_let_go(timeout=0.05)


def test_linux_without_ydotool_falls_back_to_clipboard(monkeypatch):
    copied = []
    monkeypatch.setattr(output, "IS_LINUX", True)
    monkeypatch.setattr(output.shutil, "which", lambda _: None)
    monkeypatch.setattr(clipboard, "copy", copied.append)
    assert output.type_text("hello ") == "copied"
    assert copied == ["hello"]
