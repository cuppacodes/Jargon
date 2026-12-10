"""Opening the user's own files (vocabulary, styles, notes) in their default editor."""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from jargon.config import IS_LINUX, IS_MACOS

log = logging.getLogger(__name__)


def edit(path: Path, example: str) -> None:
    """Open a text file, first creating it with commented examples if it isn't there."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(example, encoding="utf-8")
    show(path)


def show(path: Path) -> None:
    """Open a file in the default editor, or a folder in the file manager."""
    try:
        if IS_MACOS:
            subprocess.Popen(["open", *([] if path.is_dir() else ["-t"]), str(path)])
        elif IS_LINUX:
            from jargon.notify_linux import system_env

            subprocess.Popen(["xdg-open", str(path)], env=system_env(), start_new_session=True)
        elif path.is_dir() or path.suffix in (".txt", ".md"):
            os.startfile(path)  # type: ignore[attr-defined]  # Windows only
        else:  # .toml has no program of its own on Windows
            subprocess.Popen(["notepad.exe", str(path)])
    except OSError as e:
        log.warning("Could not open %s: %s", path, e)
