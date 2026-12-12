import subprocess

import pytest

from jargon import autosetup, cli, notify_linux, service
from jargon.config import Config
from jargon.hotkey import describe


@pytest.mark.parametrize(
    ("already_running", "title"),
    [(False, "Jargon is running"), (True, "Jargon is already running")],
)
def test_announce(monkeypatch, already_running, title):
    shown = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **_: shown.append(cmd[-2:]))
    notify_linux.announce("Ctrl+Alt+J", already_running)
    assert shown == [[title, "Press Ctrl+Alt+J to dictate."]]


def test_opening_the_app_twice_says_it_is_already_running(monkeypatch):
    def port_in_use(config, binder):
        raise SystemExit(0)

    shown = []
    monkeypatch.setattr(cli.cfg, "IS_LINUX", True)
    monkeypatch.setattr(cli, "_setup_logging", lambda: None)
    monkeypatch.setattr(service, "Service", port_in_use)
    monkeypatch.setattr(autosetup, "run", lambda start_at_login: None)
    monkeypatch.setattr(autosetup, "import_gnome_shortcuts", lambda config: config)
    monkeypatch.setattr(notify_linux, "announce", lambda key, already_running: shown.append(key))
    with pytest.raises(SystemExit):
        cli.run_app(Config(hotkey="double ctrl+alt+j"), None)
    assert shown == [describe("double <ctrl>+<alt>+j")]


def test_missing_notify_send_is_harmless(monkeypatch):
    def missing(*_args, **_kwargs):
        raise FileNotFoundError("notify-send")

    monkeypatch.setattr(subprocess, "run", missing)
    notify_linux.announce("Ctrl+Alt+J")


def test_ask_returns_the_answer_or_none(monkeypatch):
    answers = iter([(0, "ctrl+shift+k\n"), (1, "")])

    def zenity(cmd, **_):
        code, out = next(answers)
        return subprocess.CompletedProcess(cmd, code, out, "")

    monkeypatch.setattr(subprocess, "run", zenity)
    assert notify_linux.ask("Change shortcut", "Type…", "ctrl+alt+j") == "ctrl+shift+k"
    assert notify_linux.ask("Change shortcut", "Type…", "ctrl+alt+j") is None
