"""Styles: named sets of rules for the text, each with its own hotkey, in styles.toml.

The style named `default` is Custom Instructions: the normal dictate hotkey and new notes use
it. A style's `instruction` is free text for the optional rewriter (rewriter.py), and its
`translate` a language for the optional translator (translator.py); the rules here always
work, without either.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT = "default"
NAME = re.compile(r"[a-z0-9_-]{1,20}")  # short: Linux sends it over a 64-byte line
RULES = ("remove_fillers", "lowercase", "capitalise", "full_stop", "bullets")

EXAMPLE = """\
# Jargon styles. Each [table] is a style; [default] is used by the normal dictate hotkey and
# by new notes ("Custom instructions"). Lines starting with # are ignored.
#
# Rules, all optional and off unless set to true:
#   remove_fillers   drop um, uh, er, and "you know" at the start of a clause
#   lowercase        all lower case
#   capitalise       a capital letter at the start of each sentence
#   full_stop        end with a full stop
#   bullets          one "- " line per sentence
#   replace          exact words to swap, e.g. replace = { "gonna" = "going to" }
# instruction = "..."  free text for the optional rewriter, e.g. "Make it more formal."
# translate = "fr"     into de, el, es, fr, it, nl, pl, pt or ro, with the optional translator
#                      (the rewriter is too small to translate well)
# hotkey = "ctrl+alt+e"  (ctrl+option+e on macOS) dictates in that style; put double,
#   triple or hold in front for a gesture, e.g. "double ctrl+alt+j" (no hold on Linux)

[default]
# remove_fillers = true

# [email]
# hotkey = "ctrl+alt+e"
# remove_fillers = true
# capitalise = true
# full_stop = true
# instruction = "Rewrite as a short, polite email. Keep my wording where possible."

# [french]
# hotkey = "ctrl+alt+f"
# translate = "fr"

# [bullets]
# hotkey = "ctrl+alt+b"
# bullets = true
"""


class StyleError(ValueError):
    pass


@dataclass(frozen=True)
class Style:
    name: str = DEFAULT
    hotkey: str = ""  # Jargon's form, e.g. '<ctrl>+<alt>+e' or 'double <ctrl>+<alt>+e'
    remove_fillers: bool = False
    lowercase: bool = False
    capitalise: bool = False
    full_stop: bool = False
    bullets: bool = False
    replace: dict[str, str] = field(default_factory=dict)
    instruction: str = ""
    translate: str = ""  # a language code from translator.LANGUAGES

    def apply(self, text: str) -> str:
        """The rules, always in this order."""
        for wrong, right in self.replace.items():
            text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", right, text)
        if self.remove_fillers:
            text = without_fillers(text)
        if self.lowercase:
            text = text.lower()
        if self.capitalise:
            text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m[1] + m[2].upper(), text)
        if self.full_stop:
            text = text.rstrip()
            if text and text[-1] not in ".!?…":
                text = text.rstrip(",;:") + "."
        if self.bullets:
            sentences = re.split(r"(?<=[.!?])\s+", text.strip())
            text = "\n".join(f"- {s}" for s in sentences if s)
        return text


FILLERS = r"(?:u+m+|u+h+m*|e+r+m*|h+m+|a+h+)"


def without_fillers(text: str) -> str:
    """'Um, so, uh, we ship it. You know, today.' -> 'So, we ship it. Today.'"""
    starts = r"(^|[.!?]\s+)"  # a sentence starting with a filler keeps its capital letter
    text = re.sub(
        rf"{starts}(?:{FILLERS}|you know)[,.]?\s+(\w)",
        lambda m: m[1] + m[2].upper(),
        text,
        flags=re.I,
    )
    text = re.sub(rf",?\s*\b{FILLERS}\b,?(?=[\s.!?]|$)", ",", text, flags=re.I)  # mid-sentence
    text = re.sub(r",\s*you know,", ",", text, flags=re.I)
    text = re.sub(r",(\s*[,.!?])", r"\1", text)  # tidy the commas left behind
    text = re.sub(r",(?=\w)", ", ", text)
    text = re.sub(r"^,\s*|,\s*$", "", text.strip())
    return text if re.search(r"\w", text) else ""  # nothing but fillers


@dataclass
class Styles:
    styles: dict[str, Style] = field(default_factory=lambda: {DEFAULT: Style()})
    problem: str = ""  # why styles.toml couldn't be used, for the menu's status line

    def get(self, name: str) -> Style:
        return self.styles.get(name) or self.styles.get(DEFAULT) or Style()

    def hotkeys(self) -> dict[str, str]:
        """Each style's hotkey -> its name."""
        return {s.hotkey: s.name for s in self.styles.values() if s.hotkey}


def load(path: Path, taken: tuple[str, ...] = ()) -> Styles:
    """styles.toml, checked. If anything is wrong, every style is plain text and `problem`
    says why. taken: hotkeys Jargon already uses, which no style may have."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Styles()
    except (OSError, tomllib.TOMLDecodeError) as e:
        return Styles(problem=f"styles.toml: {e}")
    try:
        return Styles(_check(raw, taken))
    except StyleError as e:
        return Styles(problem=f"styles.toml: {e}")


def _checks() -> dict[str, tuple[Callable[[object], bool], str]]:
    """Each setting but hotkey: a test of its value, and what to say if it fails."""
    from jargon.translator import LANGUAGES

    def is_text(value: object) -> bool:
        return isinstance(value, str)

    return {
        **{
            rule: (lambda value: isinstance(value, bool), "must be true or false") for rule in RULES
        },
        "replace": (
            lambda value: isinstance(value, dict) and all(map(is_text, value.values())),
            'must look like { "from" = "to" }',
        ),
        "instruction": (is_text, "must be text in quotes"),
        "translate": (
            lambda value: is_text(value) and value in LANGUAGES,
            f"must be one of {', '.join(LANGUAGES)}",
        ),
    }


def _check(raw: dict, taken: tuple[str, ...]) -> dict[str, Style]:
    checks = _checks()
    styles: dict[str, Style] = {DEFAULT: Style()}
    used = set(taken)
    for name, table in raw.items():
        if not isinstance(table, dict):
            raise StyleError(f"'{name}' must be a [table]")
        if not NAME.fullmatch(name):
            raise StyleError(f"style names use a-z, 0-9, - and _, up to 20 ('{name}')")
        for key, value in table.items():
            if key == "hotkey":
                table[key] = _hotkey(name, value, used)
            elif key not in checks:
                raise StyleError(f"[{name}] unknown setting '{key}'")
            elif not checks[key][0](value):
                raise StyleError(f"[{name}] {key} {checks[key][1]}")
        styles[name] = Style(name=name, **table)
    return styles


def _hotkey(name: str, value: object, used: set[str]) -> str:
    """A style's hotkey in pynput form; it may not be one Jargon or another style uses."""
    from jargon.hotkey import parse

    if name == DEFAULT:
        raise StyleError("[default] uses the dictate hotkey; set that in the menu")
    try:
        hotkey = parse(value)
    except (AttributeError, ValueError) as e:
        raise StyleError(f"[{name}] hotkey: {e}") from None
    if hotkey in used:
        raise StyleError(f"[{name}] hotkey is already used")
    used.add(hotkey)
    return hotkey
