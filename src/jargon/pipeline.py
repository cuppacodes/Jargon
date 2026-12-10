"""What happens to the text between the speech model and its destination.

Each step is a plain function of str -> str. The steps are built when a recording starts, from
files the user may have just edited, and stay the same until it ends.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from jargon import config as cfg
from jargon import styles, vocabulary

if TYPE_CHECKING:
    from jargon.daemon import Job

Step = Callable[[str], str]


def vocabulary_file() -> Path:
    return cfg.config_dir() / "vocabulary.txt"


def styles_file() -> Path:
    return cfg.config_dir() / "styles.toml"


def build(job: Job | None = None) -> Step:
    """The steps for the next recording, read fresh from the user's files."""
    style = styles.load(styles_file()).get(job.style if job else styles.DEFAULT)
    steps: list[Step] = [vocabulary.load(vocabulary_file()).apply, style.apply]

    def run(text: str) -> str:
        for step in steps:
            text = step(text)
        return text

    return run
