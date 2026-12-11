"""Command-line entry point: `jargon daemon | app | toggle | again | note | status |
transcribe | download`."""

from __future__ import annotations

import argparse
import logging
import sys
from typing import TYPE_CHECKING

from jargon import config as cfg
from jargon import ipc
from jargon.service import Service

if TYPE_CHECKING:
    pass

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
    service = Service(config)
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
        service = Service(config)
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
    service.menu = ui
    service.listen_for_hotkeys(config.types)
    service.watch_styles(lambda: settings.config.types)
    threading.Thread(target=service.server.serve_forever, daemon=True).start()
    try:
        ui.run()  # the menu-bar/tray event loop must own the main thread
    finally:
        service.server.shutdown()
        service.close()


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
