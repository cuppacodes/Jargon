"""Deliver text to the user: the clipboard, or simulated typing into the focused app."""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Callable

from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS

Output = Callable[[str], str]  # delivers text, returns how: "typed" or "copied"

log = logging.getLogger(__name__)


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


def type_text(text: str) -> str:
    if IS_LINUX:
        try:
            _run(["ydotool", "type", "--", text])  # GNOME blocks app-level typing
        except (OutputError, subprocess.CalledProcessError) as e:
            log.warning("ydotool can't type (%s); copied to the clipboard instead", e)
            copy_to_clipboard(text.strip())
            return "copied"
    elif IS_MACOS and not _macos_may_type():
        log.warning("No Accessibility permission; copied to the clipboard instead")
        copy_to_clipboard(text.strip())
        return "copied"
    else:
        from pynput.keyboard import Controller

        Controller().type(text)
    return "typed"


def _macos_may_type() -> bool:
    """macOS silently drops simulated keys from apps without Accessibility permission."""
    try:
        from ApplicationServices import AXIsProcessTrusted
    except ImportError:
        return True
    return bool(AXIsProcessTrusted())


def make_output(mode: str) -> Output:
    if mode == "type":
        # Trailing space so consecutive dictations don't run together.
        return lambda text: type_text(text + " ")

    def copy(text: str) -> str:
        copy_to_clipboard(text)
        return "copied"

    return copy
