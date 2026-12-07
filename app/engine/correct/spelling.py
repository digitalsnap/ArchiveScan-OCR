"""The dictionary rule: which real words an unsure OCR reading could have been.

Candidates are tried in tiers, most likely first:

1. one typical OCR misreading undone ("rn" -> "m", "0" -> "o", "cl" -> "d", ...)
2. two of them
3. any single-letter slip (missing, extra, swapped or wrong letter), for words of 4+ letters

The first tier that has a real word decides. One word: that is the fix. Several: they are
the options a language model may choose from (or the word stays for the approver).

A word cut off at the edge of a photo ("HARACTER") is read well but has lost letters on one
side; :func:`complete` puts them back in the same way, with its own tiers.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.engine.correct.lexicon import Lexicon

LETTERS = "abcdefghijklmnopqrstuvwxyzñ"
MAX_OPTIONS = 6
_PAIRS = [("rn", "m"), ("cl", "d"), ("li", "h"), ("ii", "u"), ("vv", "w"), ("in", "m"),
          ("ri", "n"), ("l", "i"), ("1", "l"), ("1", "i"), ("0", "o"), ("5", "s"),
          ("8", "b"), ("6", "b"), ("e", "c"), ("o", "a"), ("u", "n"), ("h", "b"), ("q", "g"),
          ("v", "y"), ("f", "t"), ("n", "ñ"), ("[", "i"), ("|", "i"), ("|", "l"), ("!", "i"),
          ("t", "l")]
CONFUSIONS = tuple(dict.fromkeys(_PAIRS + [(b, a) for a, b in _PAIRS]))
NUMBER_LOOKALIKES = {"O": "0", "o": "0", "D": "0", "I": "1", "l": "1", "|": "1", "i": "1",
                     "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2", "G": "6", "b": "6",
                     "g": "9", "q": "9"}
_TOKEN = re.compile(r"([\"'(\[“‘�]*)(.*?)([.,;:!?)\]\"'”’�]*)", re.DOTALL)
_PLAIN_WORD = re.compile(r"[^\W\d_]+")


@dataclass
class Suggestion:
    """What the dictionary rule says about one unsure word."""

    kind: Literal["keep", "fix", "choose", "none"]
    word: str = ""                                    # for "fix"
    options: list[str] = field(default_factory=list)  # for "choose", OCR reading excluded


def split_token(token: str) -> tuple[str, str, str]:
    """'(Departrnent,' -> ('(', 'Departrnent', ','): punctuation around a word is kept."""
    match = _TOKEN.fullmatch(token)
    assert match is not None  # the pattern matches any string
    lead, core, tail = match.groups()
    if not core:  # all punctuation
        return "", token, ""
    return lead, core, tail


def _swaps(word: str) -> set[str]:
    found = set()
    for a, b in CONFUSIONS:
        start = word.find(a)
        while start >= 0:
            found.add(word[:start] + b + word[start + len(a):])
            start = word.find(a, start + 1)
    return found


def _edits(word: str) -> set[str]:
    splits = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    found = {a + b[1:] for a, b in splits if b}
    found |= {a + b[1] + b[0] + b[2:] for a, b in splits if len(b) > 1}
    found |= {a + c + b[1:] for a, b in splits if b for c in LETTERS}
    found |= {a + c + b for a, b in splits for c in LETTERS}
    return found


def fix_number(core: str) -> str | None:
    """'2O16' -> '2016' when most characters are digits and the rest look like digits."""
    digits = sum(ch.isdigit() for ch in core)
    if digits == 0 or digits * 2 < len(core):
        return None
    fixed = "".join(NUMBER_LOOKALIKES.get(ch, ch) for ch in core)
    return fixed if fixed != core and re.fullmatch(r"[\d,./-]+", fixed) else None


def _mostly_capitals(core: str) -> bool:
    letters = [ch for ch in core if ch.isalpha()]
    upper = sum(ch.isupper() for ch in letters)
    return len(letters) > 1 and (upper == len(letters) or (len(letters) >= 4
                                                           and upper >= len(letters) - 1))


def styled(core: str, word: str, lexicons: Sequence[Lexicon], before: str) -> str:
    """Write the lower-case dictionary ``word`` the way the OCR reading ``core`` was written."""
    if _mostly_capitals(core):
        return word.upper()
    forms = {f for lex in lexicons for f in lex.forms(word) if not f.isupper()}
    if forms and all(f[:1].isupper() for f in forms):
        return sorted(forms)[0]  # only ever written with a capital: a name
    first = core[:1]
    capital = word[:1].upper() + word[1:]
    if first.lower() == word[:1]:
        return capital if first.isupper() else word
    sentence_start = not before or before[-1:] in ".:;!?"
    if first in "Il":  # the first letter itself was misread ("Iegal", "lto")
        return capital if sentence_start else word
    return capital if sentence_start else word


def known(core: str, lexicons: Sequence[Lexicon]) -> bool:
    """True if any word list has the word, or it joins real words with hyphens ("bio-data")."""
    if any(core in lex for lex in lexicons):
        return True
    parts = core.split("-")
    return len(parts) > 1 and all(len(p) > 1 and any(p in lex for lex in lexicons)
                                  for p in parts)


def suggest(core: str, base: Lexicon, local: Sequence[Lexicon] = (),
            before: str = "") -> Suggestion:
    """Apply the dictionary rule to one unsure word (``core``: the word without punctuation).

    ``base`` holds the general word lists, ``local`` the page's confident words and words
    from approved records. ``before`` is the word in front, used for a capital first letter.
    """
    lexicons = [*local, base]
    if not core or known(core, lexicons):
        return Suggestion("keep")
    number = fix_number(core)
    if number:
        return Suggestion("fix", number)
    if len(core) < 2 or sum(ch.isdigit() for ch in core) * 2 > len(core):
        return Suggestion("none")  # initials and numbers are left to the approver
    low = core.lower()
    first = _swaps(low)
    tiers = [first, set().union(*(_swaps(w) for w in first)) if first else set()]
    if len(low) >= 4 and _PLAIN_WORD.fullmatch(low):
        tiers.append(_edits(low))
    seen: set[str] = {low}
    for tier in tiers:
        found = []
        for word in sorted(tier - seen):
            if len(word) > 1 and known(word, lexicons):
                found.append(styled(core, word, lexicons, before))
        seen |= tier
        if len(found) == 1:
            return Suggestion("fix", found[0])
        if found:
            return Suggestion("choose", options=list(dict.fromkeys(found))[:MAX_OPTIONS])
    return Suggestion("none")


def _restored(low: str, cut: str) -> list[set[str]]:
    """Readings with letters put back on the cut side, fewest changes first: one letter lost;
    one lost and the half-cut letter at the edge misread; two lost."""
    if cut == "end":
        return [{w[::-1] for w in tier} for tier in _restored(low[::-1], "start")]
    return [{c + low for c in LETTERS},
            {a + b + low[1:] for a in LETTERS for b in LETTERS},
            {a + b + low for a in LETTERS for b in LETTERS}]


def complete(core: str, cut: str, base: Lexicon, local: Sequence[Lexicon] = (),
             before: str = "") -> Suggestion:
    """Put back the letters of a word cut off at the edge of a photo ("HARACTER" ->
    "CHARACTER"); ``cut`` is the side that ran off, "start" or "end".

    A real word is kept. Otherwise the first tier of :func:`_restored` with a real word
    decides, trying the page's own words and approved records' words before the general
    lists (on a page that says "NBI NUMBER", "JMBER" is "NUMBER"). More than
    ``MAX_OPTIONS`` words is too many to guess from: the word stays for the approver.
    """
    lexicons = [*local, base]
    if not core or known(core, lexicons):
        return Suggestion("keep")
    low = core.lower()
    if len(low) < 3 or not _PLAIN_WORD.fullmatch(low):
        return Suggestion("none")
    for tier in _restored(low, cut):
        for lists in (local, (base,)):
            found = sorted(w for w in tier if any(w in lex for lex in lists))
            if len(found) > MAX_OPTIONS:
                return Suggestion("none")
            options = list(dict.fromkeys(styled(core, w, lexicons, before) for w in found))
            if len(options) == 1:
                return Suggestion("fix", options[0])
            if options:
                return Suggestion("choose", options=options)
    return Suggestion("none")
