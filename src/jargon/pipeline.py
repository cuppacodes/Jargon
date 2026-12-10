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


def build(
    job: Job | None = None,
    rewrite: Callable[[str, str], str] | None = None,
    translate: Callable[[str, str], str] | None = None,
    missing: Callable[[str], None] = lambda what: None,
) -> Step:
    """The steps for the next recording, read fresh from the user's files.

    rewrite(instruction, text) and translate(text, language): the optional rewriter and
    translator, or None if they are not downloaded; then missing("rewriter"/"translator") is
    called and the style's rules still apply.
    """
    style = styles.load(styles_file()).get(job.style if job else styles.DEFAULT)
    steps: list[Step] = [vocabulary.load(vocabulary_file()).apply, style.apply]

    def run(text: str) -> str:
        for step in steps:
            text = step(text)
        return text

    # The rewriter and translator work on the whole text, once, at the end of the recording.
    finish: list[Step] = []
    if style.instruction:
        if rewrite:
            finish.append(lambda text: rewrite(style.instruction, text))
        else:
            missing("rewriter")
    if style.translate:
        if translate:
            finish.append(lambda text: translate(text, style.translate))
        else:
            missing("translator")
    if finish:

        def finish_all(text: str) -> str:
            for step in finish:
                text = step(text)
            return text

        run.finish = finish_all  # type: ignore[attr-defined]
    return run
