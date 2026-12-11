"""The service behind every way in: the daemon, its localhost server, the hotkeys, styles,
history, reading aloud and optional downloads, and what it asks the menu to show."""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from jargon import config as cfg
from jargon import ipc
from jargon.gestures import Gestures
from jargon.output import Delivered, Output

if TYPE_CHECKING:
    import numpy as np

    from jargon.daemon import Job, Plan, State

log = logging.getLogger("jargon")


class Menu(Protocol):
    """What the service asks of the menu-bar/tray icon. Called from any thread."""

    def show(self, state: State, style: str) -> None: ...
    def show_result(self, how: Delivered | str) -> None: ...  # or a problem, shown as it is
    def show_history(self, entries: list) -> None: ...
    def refresh(self) -> None: ...  # a download item's label changed
    def inform(self, title: str, text: str) -> None: ...
    def confirm(self, title: str, text: str, yes: str) -> bool: ...
    def call_on_main(self, job: Callable[..., None], *args: object) -> None: ...


class NoMenu:
    """The command-line daemon: nothing to show, and nobody to ask."""

    def show(self, state: State, style: str) -> None:
        pass

    def show_result(self, how: Delivered | str) -> None:
        pass

    def show_history(self, entries: list) -> None:
        pass

    def refresh(self) -> None:
        pass

    def inform(self, title: str, text: str) -> None:
        pass

    def confirm(self, title: str, text: str, yes: str) -> bool:
        return False

    def call_on_main(self, job: Callable[..., None], *args: object) -> None:
        job(*args)


def hotkey_setting(config: cfg.Config, setting: str) -> str:
    """A hotkey from the config in Jargon's form; the default if it can't be used."""
    from jargon.hotkey import parse

    try:
        return parse(getattr(config, setting))
    except ValueError as e:
        log.error("%s in config.toml: %s Using the default.", setting, e)
        return parse(getattr(cfg.Config(), setting))


class Service:
    """The daemon, its localhost server, and the commands its hotkeys and `jargon` send."""

    def __init__(self, config: cfg.Config, app: bool = False) -> None:
        """app: the packaged app (on Linux, it makes GNOME shortcuts for styles)."""
        from jargon import commands, downloads
        from jargon.audio import Recorder
        from jargon.daemon import Daemon, Plan
        from jargon.feedback import Feedback
        from jargon.history import History
        from jargon.insights import Insights
        from jargon.reader import Reader
        from jargon.rewriter import Rewriter
        from jargon.speaker import Speaker
        from jargon.transcriber import Transcriber
        from jargon.translator import Translator
        from jargon.voice import Voice

        self.menu: Menu = NoMenu()  # the app sets its own, once, before it starts serving
        self._downloading: dict[str, int] = {}  # downloads.ALL key -> percent
        # hotkey -> style name, from styles.toml; None until it is read, which binds all hotkeys
        self.style_hotkeys: dict[str, str] | None = None
        self._styles_seen: float | None = -1.0
        self.hotkeys = {c.name: hotkey_setting(config, c.setting) for c in commands.COMMANDS}
        self._binder = commands.binder(config.port, app)
        self._gesture_seconds = (config.tap_seconds, config.hold_seconds)
        self.gestures = Gestures({}, self.run)
        self.notes_folder = config.notes_folder
        self.history = History(config.history)
        self.insights, self.counting = Insights(), config.insights
        idle = config.idle_unload_minutes * 60  # each model unloads this long after its last use
        self.rewriter = Rewriter(config.threads, idle)
        self.translator = Translator(idle)
        self.voice = Voice(config.threads, idle)
        threads = config.threads
        self.reader = Reader(
            lambda: Speaker(downloads.READER.folder(), threads),
            idle,
            on_change=lambda reading: self.menu.refresh(),
        )
        self.read_voice, self.read_speed = config.read_voice, config.read_speed
        if cfg.IS_MACOS:  # reading the selection presses Cmd+C, which must be set up here
            from jargon.output import keyboard

            keyboard()
        self.only_my_voice = config.only_my_voice
        self.faster_rewriter = config.faster_rewriter
        self._input_device = config.input_device
        self._told: set[str] = set()  # what is missing, already said once
        self._missing_now = ""  # what is missing, to say in place of the next result
        self.feedback = Feedback(config.sounds)
        # Where dictations go and whether by phrase, as set in the menu. Replaced whole, so a
        # recording starting meanwhile sees the old settings or the new, never half of each.
        self.normal = Plan(self._output(config), by_phrase=config.types_phrases)
        self.daemon = Daemon(
            recorder=Recorder(config.input_device),
            transcriber=Transcriber(config.model_path, config.threads, idle),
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
        """Settings changed in the menu: output takes effect from the next dictation."""
        from jargon.daemon import Plan

        self.normal = Plan(self._output(config), by_phrase=config.types_phrases)
        self.only_my_voice = config.only_my_voice
        self.faster_rewriter = config.faster_rewriter
        self.read_voice, self.read_speed = config.read_voice, config.read_speed
        self.counting = config.insights
        if config.history != self.history.on:
            self.history.turn(config.history)
            self.menu.show_history(self.history.entries())

    def toggle(self, job: Job | None = None) -> None:
        """Start dictating (`job`: a style or a note), or stop the current dictation."""
        from jargon.daemon import NORMAL, State

        self.daemon.toggle(job or NORMAL)
        if self.daemon.state is State.IDLE:  # it couldn't start: reading carries on
            self.reader.resume()

    def _state_changed(self, state: State, job: Job) -> None:
        from jargon.daemon import State

        if state is State.IDLE:
            self.reader.resume()
        self.menu.show(state, job.style)

    def dictate(self, style: str) -> None:
        """Start dictating in a style (or stop the current dictation)."""
        from jargon.daemon import Job

        self.toggle(Job(style=style))

    def read(self) -> None:
        """Read the selection aloud, or stop reading."""
        from jargon import downloads, selection, ui

        if not self.reader.reading and not downloads.READER.installed():
            self.menu.show_result(ui.NEEDS["reader"])
            self.feedback.error()
        elif not self.reader.toggle(selection.text, self.read_voice, self.read_speed):
            self.menu.show_result(ui.NOTHING_TO_READ)
            self.feedback.error()

    def check_styles(self, types: bool) -> None:
        """Reload styles.toml if it changed: its hotkeys, or a message if it has a mistake. The
        first time, this binds all the hotkeys."""
        from jargon import pipeline, styles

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
            self.menu.show_result(loaded.problem)
        if loaded.hotkeys() != self.style_hotkeys:
            self.style_hotkeys = loaded.hotkeys()
            self.menu.call_on_main(self.bind_hotkeys, types)

    def watch_styles(self, types: Callable[[], bool], every: float = 2.0) -> None:
        """Check styles.toml for changes every few seconds, in the background."""
        import threading

        def watch() -> None:
            while True:
                try:
                    self.check_styles(types())
                except Exception:
                    log.exception("Could not check styles.toml")
                time.sleep(every)

        threading.Thread(target=watch, daemon=True).start()

    def note(self) -> None:
        """Start or stop dictating to a new note."""
        from jargon.daemon import NOTE

        self.toggle(NOTE)

    def _save_note(self, text: str) -> Delivered:
        from jargon import editing, notes

        path = notes.save(text, notes.folder(self.notes_folder))
        log.info("Saved a note: %s", path.name)
        editing.show(path)
        self._report(Delivered.NOTE)
        return Delivered.NOTE

    def plan_for(self, job: Job) -> Plan:
        """How a recording's text is handled. A note is written once, at the end; so is text
        the rewriter or translator works on, as they need all of it."""
        from dataclasses import replace

        from jargon import downloads, pipeline, rewriter
        from jargon.daemon import Plan

        self.reader.pause()  # before the microphone opens
        size = rewriter.installed(self.faster_rewriter)  # fixed for this recording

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
        from jargon import downloads, voice

        voiceprint = voice.load() if self.only_my_voice and downloads.VOICE.installed() else None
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

    def record_voice(self) -> Callable[[], np.ndarray]:
        """Start recording the passage read to learn your voice; call the result to stop."""
        from jargon.audio import Recorder

        recorder = Recorder(self._input_device)
        self.reader.stop()
        recorder.start()
        return recorder.stop

    def learn_voice(self, audio: np.ndarray) -> None:
        """Make a new voiceprint from the passage. Raises ValueError if too little was heard."""
        from jargon import voice
        from jargon.trim import prepare

        speech = prepare(audio, last=True)
        if speech is None:
            raise ValueError("too little speech")
        voice.save(self.voice.set_up(speech))
        log.info("Learned a new voiceprint")

    def forget_voice(self) -> None:
        from jargon import voice

        voice.forget()
        log.info("Forgot the voiceprint")

    def _missing(self, what: str) -> None:
        """A style needs a model that isn't downloaded: say so once, after the dictation."""
        if what not in self._told:
            self._missing_now = what

    def _report(self, how: Delivered) -> None:
        """Every delivery is shown here; a missing model is said in its place, once."""
        from jargon import ui

        missing, self._missing_now = self._missing_now, ""
        if missing:
            self._told.add(missing)
        self.menu.show_result(ui.NEEDS[missing] if missing else how)

    def model_item(self, key: str) -> tuple[str, bool]:
        """The label of the menu's item for an optional model ("small", "large" or
        "translator"), and whether it can be chosen."""
        from jargon import downloads, ui

        model = downloads.ALL[key]
        status = self._downloading.get(key)
        if status is None:
            status = "installed" if model.installed() else "absent"
        return ui.model_item(model.name, model.size, status)

    def download(self, key: str) -> None:
        """The menu's item for an optional model: ask, then fetch in the background, showing the
        progress in the item; or, once it is there, ask and remove it."""
        import threading

        from jargon import downloads, ui

        model = downloads.ALL[key]
        if key in self._downloading:
            return
        if model.installed():
            if self.menu.confirm(f"Remove the {model.name}?", ui.remove_text(model), ui.REMOVE):
                models = {"rewriter": self.rewriter, "translator": self.translator}
                models |= {"voice": self.voice, "reader": self.reader}
                models[model.needed_by].unload()
                model.remove()
                self.menu.refresh()
            return
        if not self.menu.confirm(f"Download the {model.name}?", ui.ABOUT[key], ui.DOWNLOAD):
            return
        self._downloading[key] = 0
        self.menu.refresh()
        finished = threading.Event()

        def watch() -> None:
            while not finished.wait(1):
                self._downloading[key] = model.progress()
                self.menu.refresh()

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
            del self._downloading[key]
            self.menu.refresh()
            if ok:
                self._told.discard(model.needed_by)
                self.menu.inform(f"The {model.name} is downloaded", ui.downloaded_text(model))
            else:
                self.menu.inform(
                    f"Could not download the {model.name}",
                    "Check the internet connection and try again from the menu.",
                )

        threading.Thread(target=run, daemon=True).start()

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
        from jargon.output import copy_to_clipboard

        try:
            copy_to_clipboard(text)
            self._report(Delivered.COPIED)
        except Exception:
            log.exception("Could not copy")
            self.feedback.error()

    def edit_styles(self) -> None:
        """Styles, and Custom instructions (the default style, in the same file)."""
        from jargon import editing, pipeline, styles

        editing.edit(pipeline.styles_file(), styles.EXAMPLE)

    def edit_vocabulary(self) -> None:
        from jargon import editing, pipeline, vocabulary

        editing.edit(pipeline.vocabulary_file(), vocabulary.EXAMPLE)

    def open_notes(self) -> None:
        from jargon import editing, notes

        where = notes.folder(self.notes_folder)
        where.mkdir(parents=True, exist_ok=True)
        editing.show(where)

    def show_insights(self) -> None:
        self.insights.show()

    def reset_insights(self) -> None:
        self.insights.reset()

    def _remember(self, text: str, words: int, seconds: float) -> None:
        if self.counting:
            try:
                self.insights.add(words, seconds)
            except OSError:
                log.exception("Could not save insights")
        if self.history.on:
            self.history.add(text)
            self.menu.show_history(self.history.entries())

    def _output(self, config: cfg.Config) -> Output:
        from jargon.output import make_output

        output = make_output(config.output)

        def deliver(text: str) -> Delivered:
            how = output(text)
            self._report(how)
            return how

        return deliver

    def bind_hotkeys(self, types: bool) -> None:
        """Make the hotkeys (the commands' and the styles') run their commands."""
        from jargon import commands

        keys: dict[str, str] = {}
        for command in commands.COMMANDS:
            keys.setdefault(self.hotkeys[command.name], command.name)
        for hotkey, name in (self.style_hotkeys or {}).items():
            keys.setdefault(hotkey, commands.style(name))
        self.gestures.stop()
        self.gestures = Gestures(keys, self.run, *self._gesture_seconds)
        gestures = self.gestures
        self._binder.bind(gestures.combos(), gestures.press, gestures.release, types)

    def run(self, command: str) -> bool:
        """Run a command (commands.COMMANDS, or `style NAME`); False if there is no such one."""
        from jargon import commands

        if command.startswith(commands.KEY):  # from a GNOME shortcut
            from jargon.hotkey import parse

            try:
                combo = parse(command.removeprefix(commands.KEY))
            except ValueError:
                return False
            self.gestures.press(combo, releases=self._binder.releases)
            return True
        if command.startswith(commands.STYLE):
            self.dictate(command.removeprefix(commands.STYLE))
            return True
        action = {
            "toggle": self.toggle,
            "again": self.again,
            "note": self.note,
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
