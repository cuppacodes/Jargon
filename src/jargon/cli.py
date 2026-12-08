"""Command-line entry point: `jargon daemon | toggle | status | download`."""

from __future__ import annotations

import argparse
import logging
import sys

from jargon import config as cfg
from jargon import ipc

log = logging.getLogger("jargon")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="jargon", description="Offline voice dictation.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("daemon", help="run the background dictation service")
    commands.add_parser("toggle", help="start or stop dictation")
    commands.add_parser("status", help="show whether the daemon is idle, recording or busy")
    download = commands.add_parser("download", help="download the speech model")
    download.add_argument("--model", help="model name (default: from config)")
    args = parser.parse_args(argv)

    try:
        config = cfg.load()
    except cfg.ConfigError as e:
        sys.exit(f"jargon: {e}")

    handlers = {"daemon": run_daemon, "toggle": toggle, "status": status, "download": fetch}
    handlers[args.command](config, args)


def run_daemon(config: cfg.Config, _args: argparse.Namespace) -> None:
    _setup_logging()

    from jargon.audio import Recorder
    from jargon.daemon import Daemon
    from jargon.feedback import Feedback
    from jargon.output import make_output
    from jargon.transcriber import Transcriber

    daemon = Daemon(
        recorder=Recorder(config.input_device),
        transcriber=Transcriber(config.model_path, config.threads),
        output=make_output(config.output),
        feedback=Feedback(config.sounds),
        max_record_seconds=config.max_record_seconds,
        idle_unload_seconds=config.idle_unload_minutes * 60,
    )

    def handle(command: str) -> str:
        if command == "toggle":
            daemon.toggle()
        elif command != "status":
            return f"error: unknown command '{command}'"
        return daemon.state.value

    try:
        server = ipc.Server(config.port, handle)
    except OSError:
        log.error("Port %d is in use; is jargon already running?", config.port)
        sys.exit(1)

    if cfg.IS_WINDOWS:
        from jargon.hotkey_windows import listen

        listen(config.hotkey, daemon.toggle)
        log.info("Hotkey %s active", config.hotkey)

    log.info("Jargon ready on %s:%d (model: %s)", ipc.HOST, config.port, config.model)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        daemon.shutdown()
        server.server_close()


def toggle(config: cfg.Config, _args: argparse.Namespace) -> None:
    _send(config, "toggle")


def status(config: cfg.Config, _args: argparse.Namespace) -> None:
    print(_send(config, "status"))


def fetch(config: cfg.Config, args: argparse.Namespace) -> None:
    from jargon.transcriber import download

    model = args.model or config.model
    target = cfg.models_dir() / model
    print(f"Downloading {model} to {target} ...")
    try:
        download(model, target)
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
