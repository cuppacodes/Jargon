"""Linux desktop pop-up: opening the app shows that it worked, even without a top-bar icon."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess

from jargon import ui

log = logging.getLogger(__name__)


def announce(shortcut: str, already_running: bool = False) -> None:
    """Say that Jargon is running and how to use it. shortcut: e.g. 'Ctrl+Alt+J', or empty."""
    _notify(
        "Jargon is already running" if already_running else ui.RUNNING, ui.how_to_dictate(shortcut)
    )


def ask(title: str, text: str, answer: str) -> str | None:
    """A GNOME box with a line of help and a text box; None if cancelled."""
    try:
        result = subprocess.run(
            [
                "zenity",
                "--entry",
                f"--title={title}",
                f"--text={text}",
                f"--entry-text={answer}",
                f"--ok-label={ui.SAVE}",
                f"--cancel-label={ui.CANCEL}",
            ],
            capture_output=True,
            text=True,
            env=system_env(),
        )
    except OSError as e:
        log.warning("Could not ask for a shortcut: %s", e)
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def confirm(title: str, text: str, yes: str) -> bool:
    """A GNOME question box; True if the user chose `yes`."""
    try:
        result = subprocess.run(
            [
                "zenity",
                "--question",
                f"--title={title}",
                f"--text={text}",
                f"--ok-label={yes}",
                f"--cancel-label={ui.CANCEL}",
                "--width=420",
            ],
            env=system_env(),
        )
    except OSError as e:
        log.warning("Could not ask: %s", e)
        return False
    return result.returncode == 0


def inform(title: str, text: str) -> None:
    try:
        subprocess.run(
            ["zenity", "--info", f"--title={title}", f"--text={text}", "--width=380"],
            env=system_env(),
        )
    except OSError:
        _notify(title, text)


def tell(title: str, text: str) -> None:
    try:
        subprocess.run(
            ["zenity", "--error", f"--title={title}", f"--text={text}"], env=system_env()
        )
    except OSError:
        _notify(title, text)


def system_env() -> dict[str, str]:
    """The environment for the desktop's own programs: the packaged app's libraries are not."""
    env = dict(os.environ)
    env.pop("LD_LIBRARY_PATH", None)
    if original := env.get("LD_LIBRARY_PATH_ORIG"):
        env["LD_LIBRARY_PATH"] = original
    return env


def explain_typing() -> None:
    """GNOME only allows typing through ydotool, which the user has to set up."""
    if shutil.which("ydotool") is None:
        _notify(
            "Typing needs ydotool",
            "Until it is set up (see the README), text is copied to the clipboard.",
        )


def _notify(title: str, body: str) -> None:
    try:
        subprocess.run(
            ["notify-send", "--app-name=Jargon", "--icon=audio-input-microphone", title, body],
            check=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as e:  # a pop-up must never stop the app
        log.warning("Could not show a notification: %s", e)
