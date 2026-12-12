"""The clipboard on each system: putting text on it, reading it, and seeing that it changed."""

from __future__ import annotations

import logging
import shutil
import subprocess

from jargon.config import IS_MACOS, IS_WINDOWS

log = logging.getLogger(__name__)


class MissingTool(RuntimeError):
    pass


def copy(text: str) -> None:
    if IS_WINDOWS:
        _write(["clip"], text.encode("utf-16"))  # clip.exe reads UTF-16 with a BOM
    elif IS_MACOS:
        _write(["pbcopy"], text.encode())
    else:
        _write(["wl-copy"], text.encode())


def paste(primary: bool = False) -> str:
    """What is on the clipboard, or "" if it can't be read. primary: Linux's selection, what
    is selected now."""
    if IS_MACOS:
        return _read(["pbpaste"])
    if IS_WINDOWS:
        return _windows_paste()
    return _read(["wl-paste", "--no-newline", *(["--primary"] if primary else [])])


def changes() -> int:
    """How many times the clipboard has changed (macOS and Windows)."""
    if IS_MACOS:
        from AppKit import NSPasteboard

        return int(NSPasteboard.generalPasteboard().changeCount())
    import ctypes

    return int(ctypes.windll.user32.GetClipboardSequenceNumber())


def _write(command: list[str], data: bytes) -> None:
    if shutil.which(command[0]) is None:
        raise MissingTool(f"'{command[0]}' is not installed")
    subprocess.run(command, input=data, check=True)


def _read(command: list[str]) -> str:
    if shutil.which(command[0]) is None:
        log.warning("'%s' is not installed", command[0])
        return ""
    result = subprocess.run(command, capture_output=True, timeout=2)
    return result.stdout.decode(errors="replace") if result.returncode == 0 else ""


def _windows_paste() -> str:
    import ctypes

    CF_UNICODETEXT = 13
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.restype = ctypes.c_wchar_p
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        text = kernel32.GlobalLock(handle) or ""
        kernel32.GlobalUnlock(handle)
        return text
    finally:
        user32.CloseClipboard()
