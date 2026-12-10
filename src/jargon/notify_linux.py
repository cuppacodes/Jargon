"""Linux desktop pop-up: opening the app shows that it worked, even without a top-bar icon."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess

log = logging.getLogger(__name__)

KEY_NAMES = {"control": "Ctrl", "primary": "Ctrl"}


def describe_gnome(binding: str) -> str:
    """'<Control><Alt>j' -> 'Ctrl+Alt+J'."""
    mods = re.findall(r"<(\w+)>", binding)
    key = re.sub(r"<\w+>", "", binding)
    names = [KEY_NAMES.get(m.lower(), m.capitalize()) for m in mods]
    return "+".join([*names, key.capitalize()])


def announce(binding: str, already_running: bool = False) -> None:
    """Say that Jargon is running and, if a GNOME shortcut is set, how to use it."""
    title = "Jargon is already running" if already_running else "Jargon is running"
    body = f"Press {describe_gnome(binding)} to dictate." if binding else ""
    _notify(title, body)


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
