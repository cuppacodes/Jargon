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
