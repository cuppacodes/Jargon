"""Command-line entry point: `jargon daemon | app | toggle | again | note | status |
transcribe | download`."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from jargon import config as cfg
from jargon import ipc

if TYPE_CHECKING:
    from jargon.daemon import Job, Plan

log = logging.getLogger("jargon")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="jargon", description="Offline voice dictation.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("daemon", help="run the background dictation service")
    commands.add_parser("app", help="run as the packaged app (first-launch setup, menu bar)")
    toggle_parser = commands.add_parser("toggle", help="start or stop dictation")
    toggle_parser.add_argument("--style", help="a style from styles.toml (e.g. email)")
    commands.add_parser("again", help="deliver the latest dictation again (needs history on)")
    commands.add_parser("note", help="start or stop dictating to a new note")
    commands.add_parser("status", help="show whether the daemon is idle, recording or busy")
    transcribe = commands.add_parser("transcribe", help="transcribe a WAV file (to check a setup)")
    transcribe.add_argument("file", help="path to a .wav file")
    fetch_parser = commands.add_parser("download", help="download the speech model")
    fetch_parser.add_argument(
        "--rewriter", choices=["small", "large"], help="instead, the optional rewriter"
    )
    fetch_parser.add_argument(
        "--translator", action="store_true", help="instead, the optional translator"
    )
    args = parser.parse_args(argv)

    try:
        config = cfg.load()
    except cfg.ConfigError as e:
        sys.exit(f"jargon: {e}")

    handlers = {
        "daemon": run_daemon,
        "app": run_app,
        "toggle": toggle,
        "again": again,
        "note": note,
        "status": status,
        "download": fetch,
        "transcribe": transcribe_file,
    }
    handlers[args.command](config, args)


def run_daemon(config: cfg.Config, _args: argparse.Namespace) -> None:
    """Background service for the command-line install."""
    _setup_logging()
    service = _Service(config)
    service.listen_for_hotkeys(config.types)
    if not cfg.IS_LINUX:  # on Linux without the app, the user binds `jargon toggle --style`
        service.check_styles(config.types)
    try:
        if cfg.IS_MACOS:  # the hotkey needs the main thread's event loop
            import threading

            from AppKit import NSApplication, NSApplicationActivationPolicyProhibited
            from PyObjCTools import AppHelper

            threading.Thread(target=service.server.serve_forever, daemon=True).start()
            app = NSApplication.sharedApplication()
            app.setActivationPolicy_(NSApplicationActivationPolicyProhibited)
            AppHelper.installMachInterrupt()  # Ctrl+C
            AppHelper.runEventLoop()
        else:
            service.server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        service.close()


def run_app(config: cfg.Config, _args: argparse.Namespace) -> None:
    """The packaged app: sets itself up, then runs like the daemon plus a menu-bar/tray icon."""
    _setup_logging()
    from jargon import autosetup
    from jargon.settings import Settings

    autosetup.run(config.port, config.start_at_login)
    import threading

    try:
        service = _Service(config)
    except SystemExit:  # another copy is running
        if cfg.IS_LINUX:
            from jargon.hotkey import describe
            from jargon.notify_linux import announce

            shortcut = autosetup.gnome_shortcut()
            announce(describe(shortcut) if shortcut else "", already_running=True)
        raise

    settings = Settings(config, service.apply, autosetup.set_start_at_login)

    def change_hotkey(hotkey: str) -> None:
        service.hotkey = hotkey
        service.listen_for_hotkeys(settings.config.types)
        cfg.save({"hotkey": hotkey})

    if cfg.IS_MACOS:
        from jargon.menubar_macos import MenuBar

        ui = MenuBar(
            config.hotkey,
            on_toggle=service.daemon.toggle,
            on_change_hotkey=change_hotkey,
            settings=settings,
            on_copy=service.copy,
            on_open=service.open_file,
            label_for=service.model_item,
        )
    elif cfg.IS_LINUX:
        from jargon.hotkey import describe
        from jargon.notify_linux import announce
        from jargon.tray_linux import Tray

        ui = Tray(
            autosetup.gnome_shortcut,
            on_toggle=service.daemon.toggle,
            on_change_hotkey=autosetup.set_gnome_shortcut,
            settings=settings,
            on_copy=service.copy,
            on_open=service.open_file,
            label_for=service.model_item,
        )
        shortcut = autosetup.gnome_shortcut()
        announce(describe(shortcut) if shortcut else "")
    else:
        from jargon.tray_windows import Tray

        ui = Tray(
            config.hotkey,
            on_toggle=service.daemon.toggle,
            on_change_hotkey=change_hotkey,
            settings=settings,
            on_copy=service.copy,
            on_open=service.open_file,
            label_for=service.model_item,
        )
    service.on_state_change = ui.show
    service.on_output = ui.show_result
    service.on_history = ui.show_history
    service.on_menu_change = ui.refresh
    service.inform = ui.inform
    if cfg.IS_LINUX:
        from jargon.notify_linux import confirm

        service.confirm = confirm
    else:
        service.confirm = ui.confirm
    if cfg.IS_MACOS:
        from PyObjCTools import AppHelper

        service.on_main = AppHelper.callAfter
    service.listen_for_hotkeys(config.types)
    service.watch_styles(lambda: settings.config.types)
    threading.Thread(target=service.server.serve_forever, daemon=True).start()
    try:
        ui.run()  # the menu-bar/tray event loop must own the main thread
    finally:
        service.server.shutdown()
        service.close()


class _Service:
    """The daemon, its localhost server and (on Windows/macOS) its hotkey listener."""

    def __init__(self, config: cfg.Config) -> None:
        from jargon.audio import Recorder
        from jargon.daemon import Daemon, Plan
        from jargon.feedback import Feedback
        from jargon.history import History
        from jargon.rewriter import Rewriter
        from jargon.transcriber import Transcriber
        from jargon.translator import Translator

        self.on_state_change: Callable[..., None] = lambda state, style="": None
        self.confirm: Callable[[str, str, str], bool] = lambda title, text, yes: False  # the menu's
        self.inform: Callable[[str, str], None] = lambda title, text: None
        self.on_menu_change: Callable[[], None] = lambda: None
        self._downloading: dict[str, int] = {}  # menu item -> percent
        self.on_main: Callable[..., None] = lambda job, *args: job(*args)  # macOS: main thread
        self.port, self.style_hotkeys = config.port, {}
        self._styles_seen: float | None = -1.0
        self.on_output: Callable[[str], None] = lambda how: None
        self.on_history: Callable[[list], None] = lambda entries: None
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
            on_state_change=lambda state, job: self.on_state_change(state, job.style),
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
            self.on_history(self.history.entries())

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
            self.on_output(loaded.problem)
        if loaded.hotkeys() != self.style_hotkeys:
            self.style_hotkeys = loaded.hotkeys()
            if cfg.IS_LINUX:
                from jargon import autosetup

                autosetup.set_style_shortcuts(self.port, self.style_hotkeys)
            else:
                self.on_main(self.listen_for_hotkeys, types)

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
        self.on_output(notice or how)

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
            if self.confirm(
                f"Remove the {model.name}?", ui.REMOVE_TEXT.format(size=model.size), ui.REMOVE
            ):
                self.rewriter.unload()
                self.translator.unload()
                optional.remove(model)
                self.on_menu_change()
            return
        if not self.confirm(f"Download the {model.name}?", model.text, ui.DOWNLOAD):
            return
        self._downloading[item] = 0
        self.on_menu_change()
        finished = threading.Event()

        def watch() -> None:
            while not finished.wait(1):
                self._downloading[item] = optional.progress(model)
                self.on_menu_change()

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
            self.on_menu_change()
            if ok:
                self._told.discard(model.what)
                self.inform(f"The {model.name} is downloaded", ui.DOWNLOADED_TEXT)
            else:
                self.inform(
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
            self.on_output("copied")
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
            self.on_history(self.history.entries())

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


def toggle(config: cfg.Config, args: argparse.Namespace) -> None:
    from jargon.styles import NAME

    style = getattr(args, "style", None)
    if style and not NAME.fullmatch(style):
        sys.exit(f"jargon: '{style}' is not a style name (a-z, 0-9, - and _, up to 20)")
    _send(config, f"style {style}" if style else "toggle")


def note(config: cfg.Config, _args: argparse.Namespace) -> None:
    _send(config, "note")


def again(config: cfg.Config, _args: argparse.Namespace) -> None:
    _send(config, "again")


def status(config: cfg.Config, _args: argparse.Namespace) -> None:
    print(_send(config, "status"))


def transcribe_file(config: cfg.Config, args: argparse.Namespace) -> None:
    from jargon.audio import read_wav
    from jargon.transcriber import ModelMissingError, Transcriber

    try:
        transcriber = Transcriber(config.model_path, config.threads)
        print(transcriber.transcribe(read_wav(args.file)))
    except (OSError, ValueError, ModelMissingError) as e:
        sys.exit(f"jargon: {e}")


def fetch(_config: cfg.Config, args: argparse.Namespace) -> None:
    from jargon import rewriter, translator
    from jargon.transcriber import download

    if getattr(args, "rewriter", None):
        size = rewriter.SIZES[args.rewriter]
        target, download = size.folder(), lambda _: rewriter.download(size)
    elif getattr(args, "translator", False):
        print("versorMT-EU10 is by Software Mansion S.A. (ai.swmansion.com); its licence is in")
        print("the download. Companies over US$1M yearly revenue need their licence for work.")
        target, download = translator.folder(), lambda _: translator.download()
    else:
        target = cfg.models_dir() / cfg.MODEL
    print(f"Downloading to {target} ...")
    try:
        download(target)
    except Exception as e:
        sys.exit(f"jargon: download failed: {e}")
    print("Done.")


def _send(config: cfg.Config, command: str) -> str:
    try:
        return ipc.send(config.port, command)
    except OSError:
        from jargon.feedback import Feedback

        Feedback(config.sounds).error(wait=True)
        sys.exit("jargon: daemon is not running; start it with `jargon daemon`")


def _setup_logging() -> None:
    log_dir = cfg.data_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.FileHandler(log_dir / "jargon.log")]
    if sys.stderr is not None:  # None under pythonw on Windows
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
