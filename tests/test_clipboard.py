import pytest

from jargon import clipboard


@pytest.mark.parametrize(
    ("windows", "macos", "tool"),
    [(True, False, "clip"), (False, True, "pbcopy"), (False, False, "wl-copy")],
)
def test_copy_uses_each_systems_tool(monkeypatch, windows, macos, tool):
    calls = []
    monkeypatch.setattr(clipboard, "IS_WINDOWS", windows)
    monkeypatch.setattr(clipboard, "IS_MACOS", macos)
    monkeypatch.setattr(clipboard, "_write", lambda cmd, data: calls.append(cmd[0]))
    clipboard.copy("hi")
    assert calls == [tool]


def test_copying_without_the_tool_raises(monkeypatch):
    monkeypatch.setattr(clipboard.shutil, "which", lambda _: None)
    with pytest.raises(clipboard.MissingTool, match="not installed"):
        clipboard.copy("hi")


def test_linux_reads_the_selection_or_the_clipboard(monkeypatch):
    read = []
    monkeypatch.setattr(clipboard, "IS_WINDOWS", False)
    monkeypatch.setattr(clipboard, "IS_MACOS", False)
    monkeypatch.setattr(clipboard, "_read", lambda cmd: read.append(cmd) or "")
    clipboard.paste(primary=True)
    clipboard.paste()
    assert read == [["wl-paste", "--no-newline", "--primary"], ["wl-paste", "--no-newline"]]
