"""The optional models (rewriters and translator): download with progress, and removal."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from jargon import rewriter, translator, ui


@dataclass(frozen=True)
class Model:
    key: str  # "small", "large" or "translator", as in `jargon download`
    name: str  # e.g. "rewriter: faster"
    what: str  # "rewriter" or "translator": what a style needs
    size: str
    bytes: int  # about how much it downloads, for the progress
    folder: Callable[[], Path]
    installed: Callable[[], bool]
    fetch: Callable[[], None]
    text: str  # said before downloading


def _rewriter(key: str, size: rewriter.Size, name: str, params: str, bytes_: int) -> Model:
    return Model(
        key,
        f"rewriter: {name}",
        "rewriter",
        size.size,
        bytes_,
        size.folder,
        size.installed,
        lambda: rewriter.download(size),
        ui.REWRITER_TEXT.format(size=params, download=size.size),
    )


MODELS = {
    m.key: m
    for m in (
        _rewriter("small", rewriter.SMALL, "faster", "0.8B", 571_000_000),
        _rewriter("large", rewriter.LARGE, "better", "2B", 1_564_000_000),
        Model(
            "translator",
            "translator",
            "translator",
            translator.SIZE,
            93_500_000,
            # Looked up when called, so tests can replace them.
            lambda: translator.folder(),
            lambda: translator.installed(),
            lambda: translator.download(),
            ui.TRANSLATOR_TEXT,
        ),
    )
}


def progress(model: Model) -> int:
    """How much of it is on disk so far, 0 to 99 (unfinished files included)."""
    folder = model.folder()
    done = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder.exists() else 0
    return min(99, done * 100 // model.bytes)


def remove(model: Model) -> None:
    shutil.rmtree(model.folder(), ignore_errors=True)
