"""Deliver text to the user: the clipboard, or simulated typing into the focused app."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable

from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS

Output = Callable[[str], None]


class OutputError(RuntimeError):
    pass


def _run(cmd: list[str], data: bytes | None = None) -> None:
    if shutil.which(cmd[0]) is None:
        raise OutputError(f"'{cmd[0]}' is not installed")
    subprocess.run(cmd, input=data, check=True)


def copy_to_clipboard(text: str) -> None:
    if IS_WINDOWS:
        _run(["clip"], text.encode("utf-16"))  # clip.exe reads UTF-16 with a BOM
    elif IS_MACOS:
        _run(["pbcopy"], text.encode())
    else:
        _run(["wl-copy"], text.encode())


def type_text(text: str) -> None:
    if IS_LINUX:
        _run(["ydotool", "type", "--", text])  # GNOME blocks app-level typing
    else:
        from pynput.keyboard import Controller

        Controller().type(text)


def make_output(mode: str) -> Output:
    if mode == "type":
        # Trailing space so consecutive dictations don't run together.
        return lambda text: type_text(text + " ")
    return copy_to_clipboard
