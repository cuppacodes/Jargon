"""Dictating to a new note: a dated Markdown file, opened in the default editor."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path


def folder(setting: str) -> Path:
    """Where notes go: the `notes_folder` setting, or Documents/Jargon Notes."""
    return Path(setting).expanduser() if setting else Path.home() / "Documents" / "Jargon Notes"


def save(text: str, where: Path, now: datetime | None = None) -> Path:
    """Write `text` to a new note named after the time, e.g. '2026-12-10 09-41-05.md'."""
    where.mkdir(parents=True, exist_ok=True)
    stamp = f"{now or datetime.now():%Y-%m-%d %H-%M-%S}"
    path, n = where / f"{stamp}.md", 2
    while path.exists():  # two notes in the same second
        path, n = where / f"{stamp} ({n}).md", n + 1
    path.write_text(text.strip() + "\n", encoding="utf-8")
    return path
