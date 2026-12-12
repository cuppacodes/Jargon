"""Command-line entry point: `jargon daemon | app | toggle | again | note | read | status |
transcribe | download`."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from jargon import config as cfg
from jargon import ipc
from jargon.commands import COMMANDS, binder, style

log = logging.getLogger("jargon")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="jargon", description="Offline voice dictation.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("daemon", help="run the background dictation service")
    commands.add_parser("app", help="run as the packaged app (first-launch setup, menu bar)")
    for command in COMMANDS:  # sent to the running app
        commands.add_parser(command.name, help=command.help)
    commands.choices["toggle"].add_argument("--style", help="a style from styles.toml (e.g. email)")
    key = commands.add_parser(
        "key", help="a press of Jargon's hotkey, for a desktop shortcut (tells taps apart)"
    )
    key.add_argument("keys", help="the key combination, e.g. ctrl+alt+j")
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
    fetch_parser.add_argument(
        "--voice", action="store_true", help="instead, the optional voice filter"
    )
    fetch_parser.add_argument(
        "--reader", action="store_true", help="instead, the optional read-aloud model"
    )
    args = parser.parse_args(argv)

    try:
        config = cfg.load()
    except cfg.ConfigError as e:
        sys.exit(f"jargon: {e}")

    handlers = {
        "daemon": run_daemon,
        "app": run_app,
        **{command.name: send for command in COMMANDS},
        "status": status,
        "key": press_key,
        "download": fetch,
        "transcribe": transcribe_file,
    }
    handlers[args.command](config, args)


def run_daemon(config: cfg.Config, _args: argparse.Namespace) -> None:
    """Background service for the command-line install."""
    _setup_logging()
    from jargon.service import Service

    service = Service(config, binder(config.port, app=False))
    service.check_styles()  # and binds the hotkeys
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
    from jargon.menu import Menu
    from jargon.service import Service
    from jargon.settings import Settings

    autosetup.run(config.start_at_login)
    config = autosetup.import_gnome_shortcuts(config)
    import threading

    try:
        service = Service(config, binder(config.port, app=True))
    except SystemExit:  # another copy is running
        if cfg.IS_LINUX:
            from jargon.hotkey import describe, from_config
            from jargon.notify_linux import announce

            announce(describe(from_config(config, "hotkey")), already_running=True)
        raise

    settings = Settings(config, service.apply, autosetup.set_start_at_login)

    def change_hotkey(hotkey: str) -> None:
        service.hotkeys["toggle"] = hotkey
        service.bind_hotkeys()
        cfg.save({"hotkey": hotkey})

    if cfg.IS_MACOS:
        from jargon.menubar_macos import MenuBar as Screen
    elif cfg.IS_LINUX:
        from jargon.tray_linux import Tray as Screen
    else:
        from jargon.tray_windows import Tray as Screen
    menu = Menu(service, settings, lambda: service.hotkeys["toggle"], change_hotkey, Screen)
    if cfg.IS_LINUX:
        from jargon.notify_linux import announce

        announce(menu.view().shortcut)
    service.menu = menu
    service.watch_styles()
    threading.Thread(target=service.server.serve_forever, daemon=True).start()
    try:
        menu.run()  # the menu-bar/tray event loop must own the main thread
    finally:
        service.server.shutdown()
        service.close()


def send(config: cfg.Config, args: argparse.Namespace) -> None:
    """One of COMMANDS, to the running app; `toggle --style NAME` starts that style."""
    from jargon.styles import NAME

    name = getattr(args, "style", None)
    if name and not NAME.fullmatch(name):
        sys.exit(f"jargon: '{name}' is not a style name (a-z, 0-9, - and _, up to 20)")
    _send(config, style(name) if name else args.command)


def press_key(config: cfg.Config, args: argparse.Namespace) -> None:
    from jargon.hotkey import friendly, parse, split

    try:
        keys = parse(args.keys)
    except ValueError as e:
        sys.exit(f"jargon: {e}")
    if split(keys)[0]:
        sys.exit("jargon: give the keys alone; Jargon counts the taps itself")
    keys = friendly(keys)
    print(_send(config, f"key {keys}"))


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
    from jargon import downloads, ui

    flags = {"translator": args.translator, "voice": args.voice, "reader": args.reader}
    key = args.rewriter or next((key for key, on in flags.items() if on), "speech")
    model = downloads.ALL[key]
    if model in ui.MODELS:
        print(ui.MODELS[model].about)
    print(f"Downloading to {model.folder()} ...")
    try:
        model.fetch()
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
    if sys.stderr is not None:  # None in the windowed Windows app (and under pythonw)
        handlers.append(logging.StreamHandler())
    # Libraries write there regardless (huggingface_hub's progress bars crashed every download).
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w"))  # noqa: SIM115
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )
