"""The service behind the menus: history, delivering the latest again, and the IPC commands."""

import pytest

from jargon import audio, cli, feedback, ipc, output, transcriber
from jargon.config import Config
from jargon.hotkey import friendly
from jargon.output import Delivered
from jargon.service import NoMenu, Service


class Sound:
    def __init__(self, _on):
        self.errors = 0

    def error(self, wait=False):
        self.errors += 1


class Menu(NoMenu):
    """Keeps what the service asked it to show; answers boxes with answer(title, text, yes)."""

    def __init__(self):
        self.results, self.history, self.informed, self.refreshes = [], [], [], 0
        self.answer = lambda title, text, yes: False

    def show_result(self, how):
        self.results.append(how)

    def show_history(self, entries):
        self.history.append(entries)

    def refresh(self):
        self.refreshes += 1

    def inform(self, title, text):
        self.informed.append(title)

    def confirm(self, title, text, yes):
        return self.answer(title, text, yes)


@pytest.fixture
def service(monkeypatch):
    delivered, copied = [], []
    monkeypatch.setattr(audio, "Recorder", lambda device: None)
    monkeypatch.setattr(transcriber, "Transcriber", lambda path, threads, idle: None)
    monkeypatch.setattr(feedback, "Feedback", Sound)
    monkeypatch.setattr(
        output, "make_output", lambda mode: lambda text: delivered.append(text) or Delivered.COPIED
    )
    monkeypatch.setattr(output, "copy_to_clipboard", copied.append)
    monkeypatch.setattr(ipc, "Server", lambda port, handle: None)
    s = Service(Config(history=True))
    s.delivered, s.copied, s.menu = delivered, copied, Menu()
    return s


def test_again_delivers_the_latest_dictation(service):
    shown = service.menu.history
    service._remember("first", 2, 1.0)
    service._remember("second", 2, 1.0)
    assert [text for _, text in shown[-1]] == ["second", "first"]
    assert service._handle("again") == "idle"
    assert service.delivered == ["second"]


def test_again_with_nothing_kept_plays_the_error_sound(service):
    service.again()
    assert service.delivered == [] and service.feedback.errors == 1


def test_turning_history_off_forgets_and_updates_the_menu(service):
    shown = service.menu.history
    service._remember("secret", 2, 1.0)
    service.apply(Config(history=False))
    assert shown[-1] == [] and service.history.latest() is None
    service._remember("not kept", 2, 1.0)
    assert service.history.latest() is None


def test_choosing_from_recent_copies(service):
    results = service.menu.results
    service.copy("hello")
    assert service.copied == ["hello"] and results == ["copied"]


def test_edit_vocabulary_creates_the_file_with_examples(service, monkeypatch, tmp_path):
    from jargon import editing, pipeline

    shown = []
    monkeypatch.setattr(pipeline, "vocabulary_file", lambda: tmp_path / "jargon" / "vocabulary.txt")
    monkeypatch.setattr(editing, "show", shown.append)
    service.edit_vocabulary()
    path = tmp_path / "jargon" / "vocabulary.txt"
    assert shown == [path] and path.read_text().startswith("# Jargon vocabulary")
    path.write_text("Kubernetes\n")
    service.edit_vocabulary()  # an existing file is left as it is
    assert path.read_text() == "Kubernetes\n"


def test_vocabulary_is_read_for_each_recording(monkeypatch, tmp_path):
    from jargon import pipeline

    monkeypatch.setattr(pipeline, "vocabulary_file", lambda: tmp_path / "vocabulary.txt")
    assert pipeline.build().each_piece("deploy on kubernetis") == "deploy on kubernetis"
    (tmp_path / "vocabulary.txt").write_text("Kubernetes\n")
    assert pipeline.build().each_piece("deploy on kubernetis") == "deploy on Kubernetes"


def test_note_dictation_saves_opens_and_reports(service, monkeypatch, tmp_path):
    from jargon import editing

    shown, results = [], service.menu.results
    monkeypatch.setattr(editing, "show", shown.append)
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
    from jargon import editing

    shown = []
    monkeypatch.setattr(editing, "show", shown.append)
    service.notes_folder = str(tmp_path / "notes")
    service.open_notes()
    assert shown == [tmp_path / "notes"] and (tmp_path / "notes").is_dir()


def listen_here(service, monkeypatch):
    """Hotkeys heard in Jargon itself, as on macOS and Windows; returns each set listened to."""
    from jargon import commands, hotkey
    from jargon.gestures import Gestures

    heard = []

    def listen(combos, press, release, types):
        heard.append({c: lambda c=c: (press(c), release(c)) for c in combos})  # a key press
        return lambda: None

    monkeypatch.setattr(hotkey, "listen", listen)
    monkeypatch.setattr(Gestures, "_start", lambda self, command: self._run(command))  # at once
    service._binder = commands.Listener()
    return heard


def test_hotkeys_include_history_and_notes(service, monkeypatch):
    heard, ran = listen_here(service, monkeypatch), []
    monkeypatch.setattr(service, "note", lambda: ran.append("note"))
    service.bind_hotkeys(False)
    assert list(heard[0]) == [
        "<ctrl>+<alt>+j",
        "<ctrl>+<alt>+h",
        "<ctrl>+<alt>+n",
        "<ctrl>+<alt>+r",
    ]
    heard[0]["<ctrl>+<alt>+n"]()
    assert ran == ["note"]


def test_the_dictate_hotkey_wins_a_clash(service, monkeypatch):
    heard = listen_here(service, monkeypatch)
    service.hotkeys["note"] = service.hotkeys["toggle"]
    service.bind_hotkeys(False)
    assert list(heard[0]) == ["<ctrl>+<alt>+j", "<ctrl>+<alt>+h", "<ctrl>+<alt>+r"]


def test_every_command_runs(service, monkeypatch):
    from jargon import commands

    ran = []
    monkeypatch.setattr(service.daemon, "toggle", lambda job=None: ran.append("toggle"))
    monkeypatch.setattr(service, "again", lambda: ran.append("again"))
    monkeypatch.setattr(service, "note", lambda: ran.append("note"))
    monkeypatch.setattr(service, "read", lambda: ran.append("read"))
    for command in commands.COMMANDS:
        assert service._handle(command.name) == "idle"
    assert ran == [c.name for c in commands.COMMANDS]
    assert service._handle("dance").startswith("error: unknown command")


def test_gnome_shortcuts_press_the_keys(service, monkeypatch):
    from jargon import autosetup, commands
    from jargon.gestures import Gestures

    set_up, ran = [], []
    monkeypatch.setattr(autosetup, "set_shortcuts", lambda port, combos: set_up.append(combos))
    monkeypatch.setattr(Gestures, "_start", lambda self, command: ran.append(command))
    service._binder = commands.GnomeKeys(5000)
    service.style_hotkeys = {"double <ctrl>+<alt>+j": "email"}
    service.bind_hotkeys(False)
    assert set_up == [["<ctrl>+<alt>+j", "<ctrl>+<alt>+h", "<ctrl>+<alt>+n", "<ctrl>+<alt>+r"]]
    assert service._handle("key ctrl+alt+n") == "idle" and ran == ["note"]
    service._handle("key ctrl+alt+j")
    service._handle("key ctrl+alt+j")  # GNOME sends no releases: two presses are a double tap
    assert ran == ["note", "style email"]
    assert service._handle("key ctrl+nonsense").startswith("error")


def test_the_linux_daemon_leaves_hotkeys_to_the_desktop(monkeypatch):
    from jargon import commands

    monkeypatch.setattr(commands.cfg, "IS_LINUX", True)
    assert isinstance(commands.binder(5000, app=False), commands.Unbound)
    assert isinstance(commands.binder(5000, app=True), commands.GnomeKeys)
    monkeypatch.setattr(commands.cfg, "IS_LINUX", False)
    assert isinstance(commands.binder(5000, app=True), commands.Listener)


def test_cli_has_every_command(monkeypatch):
    from jargon import commands

    sent = []
    monkeypatch.setattr(cli, "_send", lambda config, command: sent.append(command))
    for command in commands.COMMANDS:
        cli.main([command.name])
    assert sent == [c.name for c in commands.COMMANDS]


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
    assert pipeline.build(Job()).each_piece("Um, Hello There.") == "Hello There."
    assert pipeline.build(Job(style="shout")).each_piece("Um, Hello There.") == "um, hello there."


def test_style_hotkeys_follow_the_file(service, monkeypatch, tmp_path):
    from jargon import pipeline
    from jargon.daemon import Job

    heard, jobs, shown = listen_here(service, monkeypatch), [], service.menu.results
    path = tmp_path / "styles.toml"
    monkeypatch.setattr(pipeline, "styles_file", lambda: path)
    monkeypatch.setattr(service.daemon, "toggle", jobs.append)

    service.check_styles(False)  # the first look binds the hotkeys, even with no file
    service.check_styles(False)  # still no file: nothing to bind again
    assert len(heard) == 1 and list(heard[0]) == list(service.hotkeys.values())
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


def test_instructions_need_the_rewriter(monkeypatch, tmp_path):
    from jargon import pipeline
    from jargon.daemon import Job

    monkeypatch.setattr(pipeline, "styles_file", lambda: tmp_path / "styles.toml")
    monkeypatch.setattr(pipeline, "vocabulary_file", lambda: tmp_path / "vocabulary.txt")
    (tmp_path / "styles.toml").write_text(
        "[formal]\nfull_stop = true\ninstruction = 'Be formal.'\n"
    )
    without = pipeline.build(Job(style="formal"))
    assert without.each_piece("hi") == "hi." and without.at_end is None
    rewrite = pipeline.build(Job(style="formal"), lambda how, text: f"[{how}] {text}")
    assert rewrite.at_end(rewrite.each_piece("hi")) == "[Be formal.] hi."


def _style(monkeypatch, tmp_path, toml):
    from jargon import pipeline

    monkeypatch.setattr(pipeline, "styles_file", lambda: tmp_path / "styles.toml")
    monkeypatch.setattr(pipeline, "vocabulary_file", lambda: tmp_path / "vocabulary.txt")
    (tmp_path / "styles.toml").write_text(toml)


def test_rewrite_then_translate_once_at_the_end(monkeypatch, tmp_path):
    from jargon import pipeline
    from jargon.daemon import Job

    _style(monkeypatch, tmp_path, "[fr]\ninstruction = 'Be formal.'\ntranslate = 'fr'\n")
    steps = pipeline.build(
        Job(style="fr"), lambda how, text: f"{text} ({how})", lambda text, to: f"[{to}] {text}"
    )
    assert steps.at_end(steps.each_piece("hi")) == "[fr] hi (Be formal.)"


def test_missing_models_are_named(monkeypatch, tmp_path):
    from jargon import pipeline
    from jargon.daemon import Job

    _style(monkeypatch, tmp_path, "[fr]\ninstruction = 'Be formal.'\ntranslate = 'fr'\n")
    missing = []
    steps = pipeline.build(Job(style="fr"), missing=missing.append)
    assert missing == ["rewriter", "translator"] and steps.at_end is None


def test_a_missing_model_is_mentioned_once_after_the_dictation(service, monkeypatch, tmp_path):
    from jargon import rewriter, ui
    from jargon.daemon import Job

    _style(monkeypatch, tmp_path, "[formal]\ninstruction = 'Be formal.'\n")
    monkeypatch.setattr(rewriter, "installed", lambda faster=False: None)
    shown = service.menu.results
    for _ in range(2):
        service.plan_for(Job(style="formal"))
        service.normal.deliver("hello")
    assert shown == [ui.NEEDS["rewriter"], "copied"]


def test_a_missing_model_is_mentioned_even_if_nothing_was_heard(service, monkeypatch, tmp_path):
    from jargon import output, rewriter, ui
    from jargon.daemon import Job

    _style(monkeypatch, tmp_path, "[formal]\ninstruction = 'Be formal.'\n")
    monkeypatch.setattr(rewriter, "installed", lambda faster=False: None)
    monkeypatch.setattr(output, "copy_to_clipboard", lambda text: None)
    service.plan_for(Job(style="formal"))  # and nothing is delivered
    service.copy("an earlier dictation")  # from Recent
    service.copy("an earlier dictation")
    assert service.menu.results == [ui.NEEDS["rewriter"], Delivered.COPIED]


def fake_hub(monkeypatch, wait=None):
    """Hugging Face as a stand-in: writes a few bytes for each file, then waits for `wait`.
    Returns the keys of the models fetched, in order."""
    import huggingface_hub

    from jargon import downloads

    fetched = []

    def snapshot_download(repo, revision, allow_patterns, local_dir):
        [model] = [m for m in downloads.ALL.values() if m.repo == repo]
        assert revision == model.revision and allow_patterns == list(model.files)
        for name in allow_patterns:
            path = model.folder() / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x" * 1000)
        fetched.append(model.key)
        if wait:
            wait.wait(3)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot_download)
    return fetched


def finish_threads():
    import threading

    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.name != "MainThread":
            thread.join(timeout=3)


def test_downloads_ask_first(service, monkeypatch):
    fetched, asked, shown = fake_hub(monkeypatch), [], service.menu.informed
    service.menu.answer = lambda title, text, yes: asked.append(text) or len(asked) > 1
    service.download("translator")  # the first box is cancelled
    service.download("translator")
    service.download("large")
    finish_threads()
    assert "US$1M" in asked[0] and "Software Mansion" in asked[0] and "1.5 GB" in asked[2]
    assert sorted(fetched) == ["large", "translator"]
    assert "The translator is downloaded" in shown and "The rewriter: better is downloaded" in shown


def test_download_command_fetches_every_model(monkeypatch, capsys):
    from jargon import downloads

    fetched = fake_hub(monkeypatch)
    cli.main(["download"])
    cli.main(["download", "--rewriter", "small"])
    cli.main(["download", "--translator"])
    assert fetched == ["speech", "small", "translator"]
    assert all(downloads.ALL[key].installed() for key in fetched)
    assert "US$1M" in capsys.readouterr().out  # the translator's licence, before it downloads


def test_linux_question_box(monkeypatch):
    from jargon import notify_linux

    calls = []

    class Done:
        def __init__(self, code):
            self.returncode = code

    monkeypatch.setattr(
        notify_linux.subprocess, "run", lambda args, env: calls.append(args) or Done(0)
    )
    assert notify_linux.confirm("Download the translator?", "It is 90 MB.", "Download")
    assert calls[0][:2] == ["zenity", "--question"] and "--ok-label=Download" in calls[0]
    monkeypatch.setattr(notify_linux.subprocess, "run", lambda args, env: Done(1))
    assert not notify_linux.confirm("Download?", "", "Download")


def test_download_items_show_progress_then_offer_removal(service, monkeypatch):
    import threading

    from jargon import downloads

    model, release, asked = downloads.TRANSLATOR, threading.Event(), []
    fake_hub(monkeypatch, wait=release)
    service.menu.answer = lambda title, text, yes: asked.append((title, yes)) or True
    assert service.model_item("translator") == ("Download translator (90 MB)…", True)
    service.download("translator")
    assert service.model_item("translator") == ("Downloading translator… 0%", False)
    service.download("translator")  # chosen again while downloading: nothing happens
    release.set()
    finish_threads()
    assert service.model_item("translator") == ("Remove translator (90 MB)…", True)
    service.download("translator")
    assert asked == [("Download the translator?", "Download"), ("Remove the translator?", "Remove")]
    assert not model.folder().exists()
    assert service.model_item("translator")[0] == "Download translator (90 MB)…"


def test_progress_counts_what_is_on_disk():
    from dataclasses import replace

    from jargon import downloads

    model = replace(downloads.TRANSLATOR, bytes=1000)
    assert model.progress() == 0
    (model.folder() / ".cache").mkdir(parents=True)
    (model.folder() / ".cache" / "part.incomplete").write_bytes(b"x" * 420)
    assert model.progress() == 42
    (model.folder() / "done").write_bytes(b"x" * 2000)
    assert model.progress() == 99


def test_plans_follow_the_job_and_the_menu(service, monkeypatch, tmp_path):
    from jargon import rewriter
    from jargon.daemon import NOTE, Job

    _style(
        monkeypatch, tmp_path, "[tidy]\nfull_stop = true\n[formal]\ninstruction = 'Be formal.'\n"
    )
    monkeypatch.setattr(rewriter, "installed", lambda faster=False: rewriter.SMALL)
    service.apply(Config(output="type", phrase_mode=True))
    assert service.plan_for(Job(style="tidy")).by_phrase  # rules work on each phrase
    assert not service.plan_for(Job(style="formal")).by_phrase  # the rewriter needs it all
    note = service.plan_for(NOTE)
    assert note.deliver == service._save_note and not note.by_phrase
    service.apply(Config(output="type", phrase_mode=False))
    assert not service.plan_for(Job(style="tidy")).by_phrase


def test_a_broken_vocabulary_file_gives_plain_text(service, monkeypatch, tmp_path):
    from jargon import pipeline
    from jargon.daemon import Job

    def broken(*args):
        raise ValueError("bad file")

    monkeypatch.setattr(pipeline, "build", broken)
    plan = service.plan_for(Job())
    assert plan.steps.each_piece("hello") == "hello" and plan.steps.at_end is None


@pytest.mark.parametrize(
    "contract, module, name",
    [
        ("service.Menu", "menu", "Menu"),
        ("menu.Screen", "menubar_macos", "MenuBar"),
        ("menu.Screen", "tray_linux", "Tray"),
        ("menu.Screen", "tray_windows", "Tray"),
    ],
)
def test_every_part_has_what_is_asked_of_it(contract, module, name):
    """Read from the source, so the three systems' menus are checked on any system."""
    import ast
    from pathlib import Path

    folder = Path(__file__).parent.parent / "src" / "jargon"

    def methods(module, cls):
        tree = ast.parse((folder / f"{module}.py").read_text())
        [found] = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cls]
        return {
            node.name: [a.arg for a in node.args.args]
            + ([f"*{node.args.vararg.arg}"] if node.args.vararg else [])
            for node in found.body
            if isinstance(node, ast.FunctionDef)
        }

    wanted = methods(*contract.split("."))
    have = methods(module, name)
    for method, parameters in wanted.items():
        assert have.get(method) == parameters, method


def test_every_voice_is_heard_until_the_filter_is_set_up(service):
    import numpy as np

    from jargon.daemon import Job

    audio = np.ones(10, dtype=np.float32)
    assert service.plan_for(Job()).hear(audio) is audio
    service.only_my_voice = True  # on, but nothing downloaded or learned
    assert service.plan_for(Job()).hear(audio) is audio


def test_with_the_filter_on_others_are_silenced_and_it_keeps_learning(service, monkeypatch):
    import numpy as np

    from jargon import downloads, voice
    from jargon.daemon import Job

    downloads.VOICE.folder().mkdir(parents=True)
    (downloads.VOICE.folder() / downloads.VOICE.files[0]).write_bytes(b"")
    voice.save(voice.Voiceprint(np.eye(512)[0], np.zeros(512)))
    service.only_my_voice = True

    def only_mine(audio, voiceprint):
        voiceprint.count += 1
        return audio * 0

    monkeypatch.setattr(service.voice, "only_mine", only_mine)
    hear = service.plan_for(Job(note=True)).hear
    assert not hear(np.ones(10, dtype=np.float32)).any()
    assert voice.load().count == 1  # what it learned is kept

    monkeypatch.setattr(service.voice, "only_mine", lambda audio, voiceprint: 1 / 0)
    audio = np.ones(10, dtype=np.float32)
    assert service.plan_for(Job()).hear(audio) is audio  # a failing filter hears everything


def test_learning_from_silence_is_refused(service):
    import numpy as np

    with pytest.raises(ValueError):
        service.learn_voice(np.zeros(16000 * 5, dtype=np.float32))


def test_each_recording_keeps_the_rewriter_it_started_with(service, monkeypatch, tmp_path):
    from jargon import downloads, rewriter
    from jargon.daemon import Job

    _style(monkeypatch, tmp_path, "[formal]\ninstruction = 'Be formal.'\n")
    for size in (downloads.SMALL, downloads.LARGE):
        for name in size.files:
            (size.folder() / name).parent.mkdir(parents=True, exist_ok=True)
            (size.folder() / name).write_text("x")
    used = []
    monkeypatch.setattr(
        service.rewriter, "rewrite", lambda instruction, text, size: used.append(size) or text
    )
    better = service.plan_for(Job(style="formal"))
    service.apply(Config(faster_rewriter=True))
    faster = service.plan_for(Job(style="formal"))
    better.steps.at_end("hello")
    faster.steps.at_end("hello")
    assert used == [rewriter.LARGE, rewriter.SMALL]


def test_jargon_key_sends_a_press(monkeypatch):
    sent = []
    monkeypatch.setattr(cli, "_send", lambda config, command: sent.append(command) or "idle")
    cli.main(["key", "Ctrl + Alt + J"])
    assert sent == [f"key {friendly('<ctrl>+<alt>+j')}"]
    with pytest.raises(SystemExit):
        cli.main(["key", "double ctrl+alt+j"])  # a gesture is made of presses, not sent


class FakeReader:
    def __init__(self):
        self.reading, self.calls = False, []

    def toggle(self, text, voice, speed):
        self.calls.append(("toggle", text(), voice, speed))
        return bool(text())

    def pause(self):
        self.calls.append("pause")

    def resume(self):
        self.calls.append("resume")

    def stop(self):
        self.calls.append("stop")


def _install_reader():
    from jargon import downloads

    downloads.READER.folder().mkdir(parents=True)
    for name in downloads.READER.files:
        (downloads.READER.folder() / name).write_bytes(b"")


def test_reading_needs_its_download(service):
    from jargon import ui

    service.reader = FakeReader()
    service.read()
    assert service.menu.results == [ui.NEEDS["reader"]] and service.feedback.errors == 1
    assert service.reader.calls == []


def test_reading_reads_the_selection_in_the_chosen_voice(service, monkeypatch):
    from jargon import selection, ui

    _install_reader()
    service.reader = FakeReader()
    service.apply(Config(history=True, read_voice="p269", read_speed=1.25))
    monkeypatch.setattr(selection, "text", lambda: "Hello there.")
    service.read()
    assert service.reader.calls == [("toggle", "Hello there.", "p269", 1.25)]
    monkeypatch.setattr(selection, "text", lambda: "")
    service.read()
    assert service.menu.results == [ui.NOTHING_TO_READ] and service.feedback.errors == 1


def test_dictating_pauses_reading_until_it_is_over(service, monkeypatch):
    from jargon.daemon import NORMAL, State

    service.reader = FakeReader()
    service.plan_for(NORMAL)  # a recording starts
    service._state_changed(State.RECORDING, NORMAL)
    service._state_changed(State.TRANSCRIBING, NORMAL)
    assert service.reader.calls == ["pause"]
    service._state_changed(State.IDLE, NORMAL)
    assert service.reader.calls == ["pause", "resume"]


def test_a_dictation_that_cannot_start_lets_reading_carry_on(service, monkeypatch):
    service.reader = FakeReader()
    monkeypatch.setattr(service.daemon, "toggle", lambda job: service.reader.pause())
    service.toggle()
    assert service.reader.calls == ["pause", "resume"]


def test_insights_count_only_once_turned_on(service):
    service._remember("not counted", 2, 1.0)
    assert service.insights.days() == {}
    service.apply(Config(history=True, insights=True))
    service._remember("hello there friend", 3, 1.5)
    service._remember("again", 1, 0.5)
    (totals,) = service.insights.days().values()
    assert (totals.words, totals.dictations, totals.seconds) == (4, 2, 2.0)
