"""What happens to the text between the speech model and its destination.

Each step is a plain function of str -> str. The steps are built when a recording starts, from
files the user may have just edited, and stay the same until it ends.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from jargon import config as cfg
from jargon import vocabulary

Step = Callable[[str], str]


def vocabulary_file() -> Path:
    return cfg.config_dir() / "vocabulary.txt"


def build(job: object = None) -> Step:
    """The steps for the next recording, read fresh from the user's files."""
    steps: list[Step] = [vocabulary.load(vocabulary_file()).apply]

    def run(text: str) -> str:
        for step in steps:
            text = step(text)
        return text

    return run
