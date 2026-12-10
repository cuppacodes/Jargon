"""The service behind the menus: history, delivering the latest again, and the IPC commands."""

import pytest

from jargon import audio, cli, feedback, ipc, output, transcriber
from jargon.config import Config


class Sound:
    def __init__(self, _on):
        self.errors = 0

    def error(self, wait=False):
        self.errors += 1


@pytest.fixture
def service(monkeypatch):
    delivered, copied = [], []
    monkeypatch.setattr(audio, "Recorder", lambda device: None)
    monkeypatch.setattr(transcriber, "Transcriber", lambda path, threads: None)
    monkeypatch.setattr(feedback, "Feedback", Sound)
    monkeypatch.setattr(
        output, "make_output", lambda mode: lambda text: delivered.append(text) or "copied"
    )
    monkeypatch.setattr(output, "copy_to_clipboard", copied.append)
    monkeypatch.setattr(ipc, "Server", lambda port, handle: None)
    s = cli._Service(Config(history=True))
    s.delivered, s.copied = delivered, copied
    return s


def test_again_delivers_the_latest_dictation(service):
    shown = []
    service.on_history = shown.append
    service._remember("first")
    service._remember("second")
    assert [text for _, text in shown[-1]] == ["second", "first"]
    assert service._handle("again") == "idle"
    assert service.delivered == ["second"]


def test_again_with_nothing_kept_plays_the_error_sound(service):
    service.again()
    assert service.delivered == [] and service.feedback.errors == 1


def test_turning_history_off_forgets_and_updates_the_menu(service):
    shown = []
    service.on_history = shown.append
    service._remember("secret")
    service.apply(Config(history=False))
    assert shown[-1] == [] and service.history.latest() is None
    service._remember("not kept")
    assert service.history.latest() is None


def test_choosing_from_recent_copies(service):
    results = []
    service.on_output = results.append
    service.copy("hello")
    assert service.copied == ["hello"] and results == ["copied"]


def test_edit_vocabulary_creates_the_file_with_examples(service, monkeypatch, tmp_path):
    from jargon import editing, pipeline, ui

    shown = []
    monkeypatch.setattr(pipeline, "vocabulary_file", lambda: tmp_path / "jargon" / "vocabulary.txt")
    monkeypatch.setattr(editing, "show", shown.append)
    service.open_file(ui.EDIT_VOCABULARY)
    path = tmp_path / "jargon" / "vocabulary.txt"
    assert shown == [path] and path.read_text().startswith("# Jargon vocabulary")
    path.write_text("Kubernetes\n")
    service.open_file(ui.EDIT_VOCABULARY)  # an existing file is left as it is
    assert path.read_text() == "Kubernetes\n"


def test_vocabulary_is_read_for_each_recording(monkeypatch, tmp_path):
    from jargon import pipeline

    monkeypatch.setattr(pipeline, "vocabulary_file", lambda: tmp_path / "vocabulary.txt")
    assert pipeline.build()("deploy on kubernetis") == "deploy on kubernetis"
    (tmp_path / "vocabulary.txt").write_text("Kubernetes\n")
    assert pipeline.build()("deploy on kubernetis") == "deploy on Kubernetes"


def test_note_dictation_saves_opens_and_reports(service, monkeypatch, tmp_path):
    from jargon import editing

    shown, results = [], []
    monkeypatch.setattr(editing, "show", shown.append)
    service.on_output = results.append
    service.notes_folder = str(tmp_path / "notes")
    assert service._save_note("Remember the milk.") == "note"
    [path] = (tmp_path / "notes").iterdir()
    assert path.suffix == ".md" and path.read_text() == "Remember the milk.\n"
    assert shown == [path] and results == ["note"]


def test_note_command_starts_a_note(service, monkeypatch):
    from jargon.daemon import NOTE

    jobs = []
    monkeypatch.setattr(service.daemon, "toggle", jobs.append)
    service._handle("note")
    assert jobs == [NOTE]


def test_open_notes_folder_makes_it(service, monkeypatch, tmp_path):
    from jargon import editing, ui

    shown = []
    monkeypatch.setattr(editing, "show", shown.append)
    service.notes_folder = str(tmp_path / "notes")
    service.open_file(ui.OPEN_NOTES)
    assert shown == [tmp_path / "notes"] and (tmp_path / "notes").is_dir()


def test_hotkeys_include_history_and_notes(service, monkeypatch):
    from jargon import hotkey

    heard = []
    monkeypatch.setattr(cli.cfg, "IS_LINUX", False)
    monkeypatch.setattr(hotkey, "listen", lambda keys, types: heard.append(keys) or (lambda: None))
    service.listen_for_hotkeys(False)
    assert list(heard[0]) == ["<ctrl>+<alt>+j", "<ctrl>+<alt>+h", "<ctrl>+<alt>+n"]
    assert heard[0]["<ctrl>+<alt>+n"] == service.note


def test_style_command_starts_that_style(service, monkeypatch):
    from jargon.daemon import Job

    jobs = []
    monkeypatch.setattr(service.daemon, "toggle", jobs.append)
    service._handle("style email")
    assert jobs == [Job(style="email")]


def test_styles_apply_to_the_recordings_text(monkeypatch, tmp_path):
    from jargon import pipeline
    from jargon.daemon import Job

    monkeypatch.setattr(pipeline, "styles_file", lambda: tmp_path / "styles.toml")
    monkeypatch.setattr(pipeline, "vocabulary_file", lambda: tmp_path / "vocabulary.txt")
    (tmp_path / "styles.toml").write_text(
        "[default]\nremove_fillers = true\n[shout]\nhotkey = 'ctrl+alt+s'\nlowercase = true\n"
    )
    assert pipeline.build(Job())("Um, Hello There.") == "Hello There."
    assert pipeline.build(Job(style="shout"))("Um, Hello There.") == "um, hello there."


def test_style_hotkeys_follow_the_file(service, monkeypatch, tmp_path):
    from jargon import hotkey, pipeline
    from jargon.daemon import Job

    heard, jobs, shown = [], [], []
    path = tmp_path / "styles.toml"
    monkeypatch.setattr(pipeline, "styles_file", lambda: path)
    monkeypatch.setattr(cli.cfg, "IS_LINUX", False)
    monkeypatch.setattr(hotkey, "listen", lambda keys, types: heard.append(keys) or (lambda: None))
    monkeypatch.setattr(service.daemon, "toggle", jobs.append)
    service.on_output = shown.append

    service.check_styles(False)  # no file: nothing to listen for again
    assert heard == []
    path.write_text("[email]\nhotkey = 'ctrl+alt+e'\n")
    service.check_styles(False)
    heard[-1]["<ctrl>+<alt>+e"]()
    assert jobs == [Job(style="email")]

    import os

    path.write_text("[email]\nhotkey = 'ctrl+alt+j'\n")  # clashes with dictation
    os.utime(path, (1, 1))
    service.check_styles(False)
    assert "<ctrl>+<alt>+e" not in heard[-1] and "already used" in shown[-1]


def test_toggle_style_names_are_checked(monkeypatch):
    sent = []
    monkeypatch.setattr(cli, "_send", lambda config, command: sent.append(command))
    cli.main(["toggle", "--style", "email"])
    cli.main(["toggle"])
    assert sent == ["style email", "toggle"]
    with pytest.raises(SystemExit):
        cli.main(["toggle", "--style", "a very long name that will not fit"])
