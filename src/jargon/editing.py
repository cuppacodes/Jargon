"""Opening the user's own files (vocabulary, styles, notes) in their default editor, and the
insights page in the browser."""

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
    """Open a file in the default editor, a folder in the file manager, or a page in the
    browser."""
    try:
        if IS_MACOS:
            in_editor = not path.is_dir() and path.suffix != ".html"
            subprocess.Popen(["open", *(["-t"] if in_editor else []), str(path)])
        elif IS_LINUX:
            from jargon.notify_linux import system_env

            subprocess.Popen(["xdg-open", str(path)], env=system_env(), start_new_session=True)
        elif path.is_dir() or path.suffix in (".txt", ".md", ".html"):
            os.startfile(path)  # type: ignore[attr-defined]  # Windows only
        else:  # .toml has no program of its own on Windows
            subprocess.Popen(["notepad.exe", str(path)])
    except OSError as e:
        log.warning("Could not open %s: %s", path, e)
