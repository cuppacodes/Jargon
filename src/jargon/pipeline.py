"""What happens to the text between the speech model and its destination.

Each step is a plain function of str -> str. The steps are built when a recording starts, from
files the user may have just edited, and stay the same until it ends.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from jargon import config as cfg
from jargon import styles, vocabulary

if TYPE_CHECKING:
    from jargon.daemon import Job

Step = Callable[[str], str]


def unchanged(text: str) -> str:
    return text


@dataclass(frozen=True)
class Steps:
    """each_piece: for each transcribed piece (vocabulary, then the style's rules).
    at_end: for the whole text, once, when the recording ends (the rewriter, then the
    translator), or None."""

    each_piece: Step = unchanged
    at_end: Step | None = None


def vocabulary_file() -> Path:
    return cfg.config_dir() / "vocabulary.txt"


def styles_file() -> Path:
    return cfg.config_dir() / "styles.toml"


def build(
    job: Job | None = None,
    rewrite: Callable[[str, str], str] | None = None,
    translate: Callable[[str, str], str] | None = None,
    missing: Callable[[str], None] = lambda what: None,
) -> Steps:
    """The steps for the next recording, read fresh from the user's files.

    rewrite(instruction, text) and translate(text, language): the optional rewriter and
    translator, or None if they are not downloaded; then missing("rewriter"/"translator") is
    called and the style's rules still apply.
    """
    style = styles.load(styles_file()).get(job.style if job else styles.DEFAULT)
    at_end: list[Step] = []
    if style.instruction:
        if rewrite:
            at_end.append(lambda text: rewrite(style.instruction, text))
        else:
            missing("rewriter")
    if style.translate:
        if translate:
            at_end.append(lambda text: translate(text, style.translate))
        else:
            missing("translator")
    return Steps(
        _chain([vocabulary.load(vocabulary_file()).apply, style.apply]),
        _chain(at_end) if at_end else None,
    )


def _chain(steps: list[Step]) -> Step:
    def run(text: str) -> str:
        for step in steps:
            text = step(text)
        return text

    return run
