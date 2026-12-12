"""The service behind every way in: the daemon, its localhost server, the hotkeys, styles,
history, reading aloud and optional downloads. The menu reads what it shows from here."""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

import numpy as np

from jargon import (
    audio,
    clipboard,
    commands,
    downloads,
    editing,
    feedback,
    hotkey,
    ipc,
    notes,
    output,
    pipeline,
    rewriter,
    selection,
    styles,
    transcriber,
    ui,
    vocabulary,
    voice,
)
from jargon import config as cfg
from jargon.daemon import NORMAL, NOTE, Daemon, Job, Plan, State
from jargon.downloads import Download
from jargon.gestures import Gestures
from jargon.history import History
from jargon.insights import Insights
from jargon.output import Delivered, Output
from jargon.reader import Reader
from jargon.rewriter import Rewriter
from jargon.speaker import Speaker
from jargon.translator import Translator
from jargon.trim import prepare
from jargon.voice import Voice

log = logging.getLogger("jargon")


class Menu(Protocol):
    """What the service asks of the menu-bar/tray icon. Called from any thread."""

    def changed(self) -> None: ...  # something it shows changed: draw it again
    def call_on_main(self, job: Callable[..., None], *args: object) -> None: ...


class NoMenu:
    """The command-line daemon: nothing to show."""

    def changed(self) -> None:
        pass

    def call_on_main(self, job: Callable[..., None], *args: object) -> None:
        job(*args)


class Service:
    """The daemon, its localhost server, and the commands its hotkeys and `jargon` send."""

    def __init__(self, config: cfg.Config, binder: commands.Binder) -> None:
        """binder: how the hotkeys are heard (commands.binder())."""
        self.menu: Menu = NoMenu()  # the app sets its own, once, before it starts serving
        self.config = config  # replaced whole by apply()
        self.result: Delivered | str = ""  # where the last dictation went, or a problem
        self.hotkeys = {c.name: hotkey.from_config(config, c.setting) for c in commands.COMMANDS}
        # hotkey -> style name, from styles.toml; None until it is read, which binds all hotkeys
        self.style_hotkeys: dict[str, str] | None = None
        self._styles_seen: float | None = -1.0
        self._binder = binder
        self.gestures = Gestures({}, self.run)
        self.history = History(config.history)
        self.insights = Insights()
        idle = config.idle_unload_minutes * 60  # each model unloads this long after its last use
        self.rewriter = Rewriter(config.threads, idle)
        self.translator = Translator(idle)
        self.voice = Voice(config.threads, idle)
        self.reader = Reader(
            lambda: Speaker(downloads.READER.folder(), config.threads),
            idle,
            on_change=lambda reading: self.menu.changed(),
        )
        # What each optional download is loaded by, to unload it before it is removed.
        self._loaded_by = {
            downloads.SMALL: self.rewriter,
            downloads.LARGE: self.rewriter,
            downloads.TRANSLATOR: self.translator,
            downloads.VOICE: self.voice,
            downloads.READER: self.reader,
        }
        self._fetching: dict[Download, int] = {}  # downloads under way -> percent
        if cfg.IS_MACOS:  # reading the selection presses Cmd+C, which must be set up here
            output.keyboard()
        self._told: set[str] = set()  # what is missing, already said once
        self._missing_now = ""  # what is missing, to say in place of the next result
        self.feedback = feedback.Feedback(config.sounds)
        # Where dictations go and whether by phrase, as set in the menu. Replaced whole, so a
        # recording starting meanwhile sees the old settings or the new, never half of each.
        self.normal = Plan(self._output(config), by_phrase=config.types_phrases)
        self.daemon = Daemon(
            recorder=audio.Recorder(config.input_device),
            transcriber=transcriber.Transcriber(config.model_path, config.threads, idle),
            feedback=self.feedback,
            plan_for=self.plan_for,
            max_record_seconds=config.max_record_seconds,
            on_state_change=self._state_changed,
            on_dictation=self._remember,
        )
        try:
            self.server = ipc.Server(config.port, self._handle)
        except OSError:
            log.info("Port %d is in use; Jargon is already running", config.port)
            sys.exit(0)
        log.info("Jargon ready on %s:%d", ipc.HOST, config.port)

    def apply(self, config: cfg.Config) -> None:
        """Settings changed in the menu: they apply from the next dictation or reading."""
        self.config = config
        self.normal = Plan(self._output(config), by_phrase=config.types_phrases)
        self.history.turn(config.history)
        self.menu.changed()

    # Dictating

    def toggle(self, job: Job = NORMAL) -> None:
        """Start dictating (`job`: a style or a note), or stop the current dictation."""
        self.daemon.toggle(job)
        if self.daemon.state is State.IDLE:  # it couldn't start: reading carries on
            self.reader.resume()

    def _state_changed(self, state: State, job: Job) -> None:
        if state is State.IDLE:
            self.reader.resume()
        else:
            self.result = ""  # a new dictation: the last one's result is old news
        self.menu.changed()

    def plan_for(self, job: Job) -> Plan:
        """How a recording's text is handled. A note is written once, at the end; so is text
        the rewriter or translator works on, as they need all of it."""
        self.reader.pause()  # before the microphone opens
        size = rewriter.installed(self.config.faster_rewriter)  # fixed for this recording

        def rewrite(instruction: str, text: str) -> str:
            return self.rewriter.rewrite(instruction, text, size)

        try:
            steps = pipeline.build(
                job,
                rewrite if size else None,
                self.translator.translate if downloads.TRANSLATOR.installed() else None,
                self._missing,
            )
        except Exception:
            log.exception("Could not read the vocabulary or styles; using plain text")
            steps = pipeline.Steps()
        hear = self._hear()
        if job.note:
            return Plan(self._save_note, steps, hear=hear)
        by_phrase = self.normal.by_phrase and steps.at_end is None
        return replace(self.normal, steps=steps, by_phrase=by_phrase, hear=hear)

    def _hear(self) -> Callable[[np.ndarray], np.ndarray]:
        """What the speech model hears: with "Hear only my voice", others' voices silenced,
        learning from yours as it goes. The voiceprint is read when the recording starts."""
        on = self.config.only_my_voice and downloads.VOICE.installed()
        voiceprint = voice.load() if on else None
        if voiceprint is None:
            return lambda audio: audio

        def hear(audio: np.ndarray) -> np.ndarray:
            try:
                mine = self.voice.only_mine(audio, voiceprint)
                voice.save(voiceprint)
                return mine
            except Exception:
                log.exception("The voice filter failed; transcribing everything heard")
                return audio

        return hear

    def _output(self, config: cfg.Config) -> Output:
        deliver_to = output.make_output(config.output)

        def deliver(text: str) -> Delivered:
            how = deliver_to(text)
            self._report(how)
            return how

        return deliver

    def _save_note(self, text: str) -> Delivered:
        path = notes.save(text, notes.folder(self.config.notes_folder))
        log.info("Saved a note: %s", path.name)
        editing.show(path)
        self._report(Delivered.NOTE)
        return Delivered.NOTE

    def _remember(self, text: str, words: int, seconds: float) -> None:
        if self.config.insights:
            try:
                self.insights.add(words, seconds)
            except OSError:
                log.exception("Could not save insights")
        if self.history.on:
            self.history.add(text)
            self.menu.changed()

    def _missing(self, what: str) -> None:
        """A style needs a model that isn't downloaded: say so once, after the dictation."""
        if what not in self._told:
            self._missing_now = what

    def _report(self, how: Delivered) -> None:
        """Every delivery is shown here; a missing model is said in its place, once."""
        missing, self._missing_now = self._missing_now, ""
        if missing:
            self._told.add(missing)
        self._show(ui.NEEDS[missing] if missing else how)

    def _show(self, result: Delivered | str) -> None:
        self.result = result
        self.menu.changed()

    def again(self) -> None:
        """Deliver the latest dictation again, as the next one would be (or the error sound)."""
        latest = self.history.latest()
        if latest is None:
            self.feedback.error()
            return
        try:
            self.normal.deliver(latest)
        except Exception:
            log.exception("Output failed")
            self.feedback.error()

    def copy(self, text: str) -> None:
        """A dictation chosen from the Recent menu. Always copied: typing into a menu is no use."""
        try:
            clipboard.copy(text)
            self._report(Delivered.COPIED)
        except Exception:
            log.exception("Could not copy")
            self.feedback.error()

    # Reading aloud

    def read(self) -> None:
        """Read the selection aloud, or stop reading."""
        if not self.reader.reading and not downloads.READER.installed():
            problem = ui.NEEDS["reader"]
        elif not self.reader.toggle(selection.text, self.config.read_voice, self.config.read_speed):
            problem = ui.NOTHING_TO_READ
        else:
            return
        self._show(problem)
        self.feedback.error()

    # The voice filter

    def record_voice(self) -> Callable[[], np.ndarray]:
        """Start recording the passage read to learn your voice; call the result to stop."""
        recorder = audio.Recorder(self.config.input_device)
        self.reader.stop()
        recorder.start()
        return recorder.stop

    def learn_voice(self, recorded: np.ndarray) -> None:
        """Make a new voiceprint from the passage. Raises ValueError if too little was heard."""
        speech = prepare(recorded, last=True)
        if speech is None:
            raise ValueError("too little speech")
        voice.save(self.voice.set_up(speech))
        log.info("Learned a new voiceprint")

    # Optional downloads

    def download_status(self, model: Download) -> str | int:
        """ "absent", "installed", or how far its download has got, in percent."""
        percent = self._fetching.get(model)
        if percent is not None:
            return percent
        return "installed" if model.installed() else "absent"

    def fetch(self, model: Download, done: Callable[[bool], None]) -> None:
        """Download in the background, with its progress in download_status; then done(ok)."""
        if model in self._fetching:
            return
        self._fetching[model] = 0
        self.menu.changed()
        finished = threading.Event()

        def watch() -> None:
            while not finished.wait(1):
                self._fetching[model] = model.progress()
                self.menu.changed()

        def run() -> None:
            watcher = threading.Thread(target=watch, daemon=True)
            watcher.start()
            try:
                model.fetch()
                ok = True
            except Exception:
                log.exception("Could not download the %s", model.name)
                ok = False
            finished.set()
            watcher.join()  # so it can't write the progress back after this
            del self._fetching[model]
            if ok:
                self._told.discard(model.needed_by)
            self.menu.changed()
            done(ok)

        threading.Thread(target=run, daemon=True).start()

    def remove(self, model: Download) -> None:
        self._loaded_by[model].unload()
        model.remove()
        self.menu.changed()

    # The user's own files

    def edit_styles(self) -> None:
        """Styles, and Custom instructions (the default style, in the same file)."""
        editing.edit(pipeline.styles_file(), styles.EXAMPLE)

    def edit_vocabulary(self) -> None:
        editing.edit(pipeline.vocabulary_file(), vocabulary.EXAMPLE)

    def open_notes(self) -> None:
        where = notes.folder(self.config.notes_folder)
        where.mkdir(parents=True, exist_ok=True)
        editing.show(where)

    # Hotkeys and commands

    def check_styles(self) -> None:
        """Reload styles.toml if it changed: its hotkeys, or a message if it has a mistake. The
        first time, this binds all the hotkeys."""
        path = pipeline.styles_file()
        try:
            seen = path.stat().st_mtime
        except OSError:
            seen = None
        if seen == self._styles_seen:
            return
        self._styles_seen = seen
        loaded = styles.load(path, tuple(self.hotkeys.values()))
        if loaded.problem:
            log.warning("%s", loaded.problem)
            self._show(loaded.problem)
        if loaded.hotkeys() != self.style_hotkeys:
            self.style_hotkeys = loaded.hotkeys()
            self.menu.call_on_main(self.bind_hotkeys)

    def watch_styles(self, every: float = 2.0) -> None:
        """Check styles.toml for changes every few seconds, in the background."""

        def watch() -> None:
            while True:
                try:
                    self.check_styles()
                except Exception:
                    log.exception("Could not check styles.toml")
                time.sleep(every)

        threading.Thread(target=watch, daemon=True).start()

    def bind_hotkeys(self) -> None:
        """Make the hotkeys (the commands' and the styles') run their commands."""
        keys: dict[str, str] = {}
        for command in commands.COMMANDS:
            keys.setdefault(self.hotkeys[command.name], command.name)
        for combo, name in (self.style_hotkeys or {}).items():
            keys.setdefault(combo, commands.style(name))
        self.gestures.stop()
        self.gestures = Gestures(keys, self.run, self.config.tap_seconds, self.config.hold_seconds)
        gestures = self.gestures
        self._binder.bind(gestures.combos(), gestures.press, gestures.release)

    def run(self, command: str) -> bool:
        """Run a command (commands.COMMANDS, or `style NAME`); False if there is no such one."""
        if command.startswith(commands.KEY):  # from a GNOME shortcut
            try:
                combo = hotkey.parse(command.removeprefix(commands.KEY))
            except ValueError:
                return False
            self.gestures.press(combo, releases=self._binder.releases)
            return True
        if command.startswith(commands.STYLE):
            self.toggle(Job(style=command.removeprefix(commands.STYLE)))
            return True
        action = {
            "toggle": self.toggle,
            "again": self.again,
            "note": lambda: self.toggle(NOTE),
            "read": self.read,
        }.get(command)
        if action:
            action()
        return action is not None

    def close(self) -> None:
        self.reader.stop()
        self.gestures.stop()
        self._binder.stop()
        self.daemon.shutdown()
        self.server.server_close()

    def _handle(self, command: str) -> str:
        if command != "status" and not self.run(command):
            return f"error: unknown command '{command}'"
        return self.daemon.state.value
