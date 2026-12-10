"""Your own words, fixed after transcription: a word list plus optional `heard -> wanted` pairs.

The speech model is left as it is. Pairs are exact (whole words, any case). Words in the list
also catch near misses ("Kubernetis" -> "Kubernetes"), but only when the spelling and the
sound are both close, and never for a common English word: wrongly changing correct text is
worse than missing a fix.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

EXAMPLE = """\
# Jargon vocabulary: words Jargon should spell your way.
# One word or name per line. Near misses are fixed too, e.g. "Kubernetis" -> "Kubernetes".
# Kubernetes
# Anthropic
#
# Or exactly what Jargon hears, then -> what you want:
# cube cuddle -> kubectl
# jay son -> JSON
"""

SIMILAR = 0.85  # spelling, as difflib's ratio
SIMILAR_SOUND = 0.75  # the consonant skeletons'
# Or a little less alike in spelling, if they sound nearly the same ("super base", "Supabase").
FAIRLY_SIMILAR, VERY_SIMILAR_SOUND = 0.8, 0.85
SHORTEST = 4  # shorter words are left alone: too many look alike
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")


@dataclass
class Vocabulary:
    words: list[str] = field(default_factory=list)
    pairs: dict[str, str] = field(default_factory=dict)

    def apply(self, text: str) -> str:
        for heard, wanted in self.pairs.items():
            text = re.sub(rf"(?<!\w){re.escape(heard)}(?!\w)", wanted, text, flags=re.I)
        if self.words:
            text = self._near_misses(text)
        return text

    def _near_misses(self, text: str) -> str:
        found = list(WORD.finditer(text))
        out, at, i = [], 0, 0
        while i < len(found):
            for size in (2, 1):  # two-word runs first: "super base" -> "Supabase"
                run = found[i : i + size]
                if len(run) < size or (size == 2 and not _only_space_between(text, run)):
                    continue
                said = " ".join(m.group() for m in run)
                wanted, score = self._match(said)
                if size == 2 and score <= max(self._match(m.group())[1] for m in run):
                    wanted = None  # a word alone fits better ("at Anthropic", not "atAnthropic")
                if wanted:
                    out.append(text[at : run[0].start()] + wanted)
                    at, i = run[-1].end(), i + size
                    break
            else:
                i += 1
        return "".join(out) + text[at:]

    def _match(self, said: str) -> tuple[str | None, float]:
        """The vocabulary word `said` should be, if any, and how alike they are."""
        plain = said.lower()
        if len(plain) < SHORTEST or (" " not in plain and plain in COMMON):
            return None, 0.0
        best, best_score = None, 0.0
        for word in self.words:
            target = word.lower()
            if target in (plain, plain.replace(" ", "")):
                return (word if word != said else None), 1.0  # at most the casing differs
            for candidate in {plain, plain.replace(" ", "")}:
                score = SequenceMatcher(None, candidate, target).ratio()
                sound = SequenceMatcher(None, _skeleton(candidate), _skeleton(target)).ratio()
                close = (score >= SIMILAR and sound >= SIMILAR_SOUND) or (
                    score >= FAIRLY_SIMILAR and sound >= VERY_SIMILAR_SOUND
                )
                if close and score > best_score:
                    best, best_score = word, score
        return best, best_score


def _only_space_between(text: str, run: list[re.Match]) -> bool:
    return text[run[0].end() : run[1].start()] == " "


def _skeleton(word: str) -> str:
    """Roughly how a word sounds: its consonants, with look-alike sounds merged."""
    word = re.sub(r"ph", "f", word.replace(" ", ""))
    word = word.translate(str.maketrans("cqzx", "kkss"))
    consonants = re.sub(r"[aeiouyhw'’-]", "", word)
    return re.sub(r"(.)\1+", r"\1", consonants)


def parse(text: str) -> Vocabulary:
    vocabulary = Vocabulary()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if "->" in line:
            heard, wanted = (part.strip() for part in line.split("->", 1))
            if heard and wanted:
                vocabulary.pairs[heard] = wanted
        else:
            vocabulary.words.append(line)
    return vocabulary


def load(path: Path) -> Vocabulary:
    """The vocabulary file, read fresh for each dictation; empty if there is none."""
    try:
        return parse(path.read_text(encoding="utf-8"))
    except OSError:
        return Vocabulary()


# Common English words are never changed to a vocabulary word, however close they look.
_COMMON_WORDS = """
    about above across after again against almost along already also although always among
    another answer anything around asked away back because become been before began begin
    behind being believe below best better between beyond black both bring brought build
    built call came cannot care case cause certain change children city clear close come
    coming common could country course cover current data days dear does doing done door
    down draw during each early earth easy either else end enough even ever every example
    face fact family far feel felt field find fine first five follow food form found four
    free friend from front full game gave general give given goes going gone good great
    green ground group grow half hand happen hard have head hear heard heart held help here
    high himself hold home hope hour house however idea important inside into issue itself
    just keep kind knew know known land large last late later learn least leave left less
    letter life light like line list little live long look made main make many matter mean
    means might mind minute money more most mother move much must name near need never next
    night nothing notice now number often once only open order other others over own page
    paper part pass past people perhaps person picture place plan play point possible power
    present problem public pull question quite rather read ready real really reason record
    remember report rest result right road room round said same saw school second seem seen
    sense sent service several shall short should show side since small social some
    something sometimes soon sound space speak special stand start state still stop story
    street strong study such sure system table take taken talk tell than thank that their
    them then there these they thing things think this those though thought three through
    time today together told took toward town true trust turn under until upon used using
    usually very voice wait walk wall want watch water week well went were what when where
    whether which while white whole whose why wide will with within without word words work
    world would write written wrong year years yes yet young your yours
"""
COMMON = set(_COMMON_WORDS.split())
