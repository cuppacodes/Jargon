"""The service behind every way in: the daemon, its localhost server, the hotkeys, styles,
history and optional downloads, and what it asks the menu to show."""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from jargon import config as cfg
from jargon import ipc

if TYPE_CHECKING:
    from jargon.daemon import Job, Plan, State

log = logging.getLogger("jargon")


class Menu(Protocol):
    """What the service asks of the menu-bar/tray icon. Called from any thread."""

    def show(self, state: State, style: str) -> None: ...
    def show_result(self, how: str) -> None: ...
    def show_history(self, entries: list) -> None: ...
    def refresh(self) -> None: ...  # a download item's label changed
    def inform(self, title: str, text: str) -> None: ...
    def confirm(self, title: str, text: str, yes: str) -> bool: ...
    def call_on_main(self, job: Callable[..., None], *args: object) -> None: ...


class NoMenu:
    """The command-line daemon: nothing to show, and nobody to ask."""

    def show(self, state: State, style: str) -> None:
        pass

    def show_result(self, how: str) -> None:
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


class Service:
    """The daemon, its localhost server and (on Windows/macOS) its hotkey listener."""

    def __init__(self, config: cfg.Config) -> None:
        from jargon.audio import Recorder
        from jargon.daemon import Daemon, Plan
        from jargon.feedback import Feedback
        from jargon.history import History
        from jargon.rewriter import Rewriter
        from jargon.transcriber import Transcriber
        from jargon.translator import Translator

        self.menu: Menu = NoMenu()  # the app sets its own, once, before it starts serving
        self._downloading: dict[str, int] = {}  # menu item -> percent
        self.port, self.style_hotkeys = config.port, {}
        self._styles_seen: float | None = -1.0
        self._stop_hotkey: Callable[[], None] = lambda: None
        self.hotkey, self.history_hotkey = config.hotkey, config.history_hotkey
        self.note_hotkey, self.notes_folder = config.note_hotkey, config.notes_folder
        self.history = History(config.history)
        self.rewriter = Rewriter(config.threads, config.idle_unload_minutes * 60)
        self.translator = Translator(config.idle_unload_minutes * 60)
        self._told: set[str] = set()  # what is missing, already said once
        self._notice = ""  # shown in place of the next result
        self.feedback = Feedback(config.sounds)
        # Where dictations go and whether by phrase, as set in the menu. Replaced whole, so a
        # recording starting meanwhile sees the old settings or the new, never half of each.
        self.normal = Plan(self._output(config), by_phrase=config.types_phrases)
        self.daemon = Daemon(
            recorder=Recorder(config.input_device),
            transcriber=Transcriber(config.model_path, config.threads),
            feedback=self.feedback,
            plan_for=self.plan_for,
            max_record_seconds=config.max_record_seconds,
            idle_unload_seconds=config.idle_unload_minutes * 60,
            on_state_change=lambda state, job: self.menu.show(state, job.style),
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
        if config.history != self.history.on:
            self.history.turn(config.history)
            self.menu.show_history(self.history.entries())

    def dictate(self, style: str) -> None:
        """Start dictating in a style (or stop the current dictation)."""
        from jargon.daemon import Job

        self.daemon.toggle(Job(style=style))

    def check_styles(self, types: bool) -> None:
        """Reload styles.toml if it changed: its hotkeys, or a message if it has a mistake."""
        from jargon import pipeline, styles

        path = pipeline.styles_file()
        try:
            seen = path.stat().st_mtime
        except OSError:
            seen = None
        if seen == self._styles_seen:
            return
        self._styles_seen = seen
        loaded = styles.load(path, (self.hotkey, self.history_hotkey, self.note_hotkey))
        if loaded.problem:
            log.warning("%s", loaded.problem)
            self.menu.show_result(loaded.problem)
        if loaded.hotkeys() != self.style_hotkeys:
            self.style_hotkeys = loaded.hotkeys()
            if cfg.IS_LINUX:
                from jargon import autosetup

                autosetup.set_style_shortcuts(self.port, self.style_hotkeys)
            else:
                self.menu.call_on_main(self.listen_for_hotkeys, types)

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

        self.daemon.toggle(NOTE)

    def _save_note(self, text: str) -> str:
        from jargon import editing, notes

        path = notes.save(text, notes.folder(self.notes_folder))
        log.info("Saved a note: %s", path.name)
        editing.show(path)
        self._report("note")
        return "note"

    def plan_for(self, job: Job) -> Plan:
        """How a recording's text is handled. A note is written once, at the end; so is text
        the rewriter or translator works on, as they need all of it."""
        from dataclasses import replace

        from jargon import pipeline, rewriter, translator
        from jargon.daemon import Plan

        try:
            steps = pipeline.build(
                job,
                self.rewriter.rewrite if rewriter.installed() else None,
                self.translator.translate if translator.installed() else None,
                self._missing,
            )
        except Exception:
            log.exception("Could not read the vocabulary or styles; using plain text")
            steps = pipeline.Steps()
        if job.note:
            return Plan(self._save_note, steps)
        by_phrase = self.normal.by_phrase and steps.at_end is None
        return replace(self.normal, steps=steps, by_phrase=by_phrase)

    def _missing(self, what: str) -> None:
        """A style needs a model that isn't downloaded: say so once, after the dictation."""
        if what not in self._told:
            from jargon import ui

            self._told.add(what)
            self._notice = ui.NEEDS[what]

    def _report(self, how: str) -> None:
        notice, self._notice = self._notice, ""
        self.menu.show_result(notice or how)

    def model_item(self, item: str) -> tuple[str, bool]:
        """The label of one of the menu's download items, and whether it can be chosen."""
        from jargon import optional, ui

        model = optional.MODELS[item]
        status = self._downloading.get(item)
        if status is None:
            status = "installed" if model.installed() else "absent"
        return ui.model_item(model.name, model.size, status)

    def download(self, item: str) -> None:
        """One of the menu's download items: ask, then fetch in the background, showing the
        progress in the item; or, once it is there, ask and remove it."""
        import threading

        from jargon import optional, ui

        model = optional.MODELS[item]
        if item in self._downloading:
            return
        if model.installed():
            if self.menu.confirm(
                f"Remove the {model.name}?", ui.REMOVE_TEXT.format(size=model.size), ui.REMOVE
            ):
                self.rewriter.unload()
                self.translator.unload()
                optional.remove(model)
                self.menu.refresh()
            return
        if not self.menu.confirm(f"Download the {model.name}?", model.text, ui.DOWNLOAD):
            return
        self._downloading[item] = 0
        self.menu.refresh()
        finished = threading.Event()

        def watch() -> None:
            while not finished.wait(1):
                self._downloading[item] = optional.progress(model)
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
            del self._downloading[item]
            self.menu.refresh()
            if ok:
                self._told.discard(model.what)
                self.menu.inform(f"The {model.name} is downloaded", ui.DOWNLOADED_TEXT)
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
            self.menu.show_result("copied")
        except Exception:
            log.exception("Could not copy")
            self.feedback.error()

    def open_file(self, item: str) -> None:
        """One of the menu's items for the user's own files (ui.FILE_ITEMS)."""
        from jargon import editing, pipeline, ui, vocabulary

        if item in (ui.DOWNLOAD_SMALL, ui.DOWNLOAD_LARGE, ui.DOWNLOAD_TRANSLATOR):
            self.download(item)
        elif item in (ui.EDIT_STYLES, ui.CUSTOM_INSTRUCTIONS):
            from jargon import styles

            editing.edit(pipeline.styles_file(), styles.EXAMPLE)
        elif item == ui.EDIT_VOCABULARY:
            editing.edit(pipeline.vocabulary_file(), vocabulary.EXAMPLE)
        elif item == ui.OPEN_NOTES:
            from jargon import notes

            where = notes.folder(self.notes_folder)
            where.mkdir(parents=True, exist_ok=True)
            editing.show(where)

    def _remember(self, text: str) -> None:
        if self.history.on:
            self.history.add(text)
            self.menu.show_history(self.history.entries())

    def _output(self, config: cfg.Config) -> Callable[[str], str]:
        from jargon.output import make_output

        output = make_output(config.output)

        def deliver(text: str) -> str:
            how = output(text)
            self._report(how)
            return how

        return deliver

    def listen_for_hotkeys(self, types: bool) -> None:
        if cfg.IS_LINUX:
            return  # GNOME's own shortcuts run `jargon toggle` and `jargon again`
        from jargon.hotkey import listen

        hotkeys = {self.hotkey: self.daemon.toggle}
        for hotkey, action in ((self.history_hotkey, self.again), (self.note_hotkey, self.note)):
            hotkeys.setdefault(hotkey, action)  # the dictate hotkey wins a clash
        for hotkey, style in self.style_hotkeys.items():
            hotkeys.setdefault(hotkey, lambda style=style: self.dictate(style))
        self._stop_hotkey()
        self._stop_hotkey = listen(hotkeys, types)
        log.info("Hotkeys active: %s", ", ".join(hotkeys))

    def close(self) -> None:
        self._stop_hotkey()
        self.daemon.shutdown()
        self.server.server_close()

    def _handle(self, command: str) -> str:
        if command == "toggle":
            self.daemon.toggle()
        elif command == "again":
            self.again()
        elif command == "note":
            self.note()
        elif command.startswith("style "):
            self.dictate(command.removeprefix("style "))
        elif command != "status":
            return f"error: unknown command '{command}'"
        return self.daemon.state.value
