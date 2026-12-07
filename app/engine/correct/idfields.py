"""ID pages: dates, numbers and the MRZ's values put right where the reading slipped on a
look-alike character, and values that cannot be right highlighted for the approver.

Runs only on a document that :func:`app.engine.idcard.kind_of` takes for an ID, over every
word (a look-alike is often read with confidence). A word is changed only when swapping
look-alike characters (O and 0, B and 8, ...) makes it fit a known format exactly, or when
the passport's MRZ, whose check digits all agree, says what it must be. A changed word keeps
the reading in ``Run.ai_from`` like every automatic change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.engine import idcard
from app.engine.correct import spans
from app.engine.correct.guards import LOOKALIKES, distance
from app.engine.correct.spelling import NUMBER_LOOKALIKES, split_token
from app.engine.document import EditableDocument

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
LETTER_LOOKALIKES = {"0": "O", "1": "I", "2": "Z", "4": "A", "5": "S", "6": "G", "8": "B",
                     "|": "I"}
BLOOD_TYPES = frozenset({"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"})
YEARS = range(1900, 2100)
MIN_NAME = 4  # letters: shorter MRZ name words are not compared with the printed names
_YMD = re.compile(r"(\d{4})([/-])(\d{1,2})\2(\d{1,2})")
_DMY = re.compile(r"(\d{1,2})([/-])(\d{1,2})\2(\d{4})")
_LICENSE = re.compile(r"[A-Z]\d{2}-\d{2}-\d{6}")          # driver's license number
_LICENSE_SHAPE = re.compile(r"[A-Z0-9|]{3}-[A-Z0-9|]{2}-[A-Z0-9|]{6}")
_LICENSE_START = re.compile(r"[A-Z0-9|]{3}-[A-Z0-9|]{2}-[A-Z0-9|]{1,5}")  # its last digits cut off
_DIGITS_SHAPE = re.compile(r"[0-9OIlSBZG|]{1,5}")
_BLOCK = re.compile(r"8\d{1,3}")    # B7 of "B7 L15 P2" (block, lot, phase) read as 87
_LOT = re.compile(r"L\d{1,4}")
_BLOOD_SHAPE = re.compile(r"[ABO048]{1,2}[+-]")


@dataclass
class IdOutcome:
    """Counts only (never text): words changed, and words highlighted as impossible."""

    fixed: int = 0
    flagged: int = 0


@dataclass
class _Word:
    block: int
    run: int
    token: str
    lead: str
    core: str
    tail: str


def check_id(document: EditableDocument) -> IdOutcome:
    """Apply the ID rules to ``document`` in place (call only for an ID page)."""
    outcome = IdOutcome()
    words = _words(document)
    for i in range(len(words)):
        _spelled_date(document, words, i, outcome)
        _number_date(document, words[i], outcome)
        _split_license(document, words, i, outcome)
        _license_number(document, words[i], outcome)
        _block_and_lot(document, words, i, outcome)
        _blood_type(document, words[i], outcome)
    _cross_check(document, _words(document), outcome)
    return outcome


def is_id(document: EditableDocument) -> bool:
    """True when the document reads as a passport or ID card."""
    return idcard.kind_of([token for _, _, token in spans.reading_words(document)]) is not None


def _words(document: EditableDocument) -> list[_Word | None]:
    """Every word in reading order; None for words inside longer runs (not changed)."""
    found: list[_Word | None] = []
    for b, r, token in spans.reading_words(document):
        if r < 0:
            found.append(None)
            continue
        lead, core, tail = split_token(token)
        found.append(_Word(b, r, token, lead, core, tail))
    return found


def _digits(text: str) -> str:
    return "".join(NUMBER_LOOKALIKES.get(ch, ch) for ch in text)


def _letters(text: str) -> str:
    return "".join(LETTER_LOOKALIKES.get(ch, ch) for ch in text).upper()


def _fix(document: EditableDocument, word: _Word, core: str, outcome: IdOutcome) -> None:
    if core == word.core:
        return
    target = spans.Target(word.block, word.run, word.token, word.lead, word.core, word.tail,
                          "", "")
    spans.apply_fix(document, target, core)
    word.core, word.token = core, f"{word.lead}{core}{word.tail}"
    outcome.fixed += 1


def _flag(document: EditableDocument, word: _Word, outcome: IdOutcome) -> None:
    run = document.blocks[word.block].runs[word.run]
    if not run.weak:
        run.weak = True
        outcome.flagged += 1


def _spelled_date(document: EditableDocument, words: list[_Word | None], i: int,
                  outcome: IdOutcome) -> None:
    """``O7 OCT 1991`` -> ``07 OCT 1991``; an impossible day or year is highlighted."""
    window = words[i:i + 3]
    if len(window) < 3 or any(w is None for w in window):
        return
    day, month, year = window  # type: ignore[misc]
    name = _letters(month.core)
    if name not in MONTHS or not (any(ch.isdigit() for ch in day.core)
                                  and any(ch.isdigit() for ch in year.core)):
        return
    d, y = _digits(day.core), _digits(year.core)
    if not (d.isdigit() and len(d) <= 2 and y.isdigit() and len(y) == 4):
        return
    if not 1 <= int(d) <= 31:
        _flag(document, day, outcome)
    if int(y) not in YEARS:
        _flag(document, year, outcome)
    if 1 <= int(d) <= 31 and int(y) in YEARS:
        _fix(document, day, d, outcome)
        _fix(document, month, name if month.core.isupper() else name.title(), outcome)
        _fix(document, year, y, outcome)


def _number_date(document: EditableDocument, word: _Word | None, outcome: IdOutcome) -> None:
    """``2O31/O5/17`` -> ``2031/05/17``; ``7031/05/17`` (no such year) is highlighted."""
    if word is None or sum(ch.isdigit() for ch in word.core) < 4:
        return
    text = _digits(word.core)
    ymd, dmy = _YMD.fullmatch(text), _DMY.fullmatch(text)
    if ymd:
        year, first, second = int(ymd[1]), int(ymd[3]), int(ymd[4])
        right = year in YEARS and 1 <= first <= 12 and 1 <= second <= 31
    elif dmy:
        first, second, year = int(dmy[1]), int(dmy[3]), int(dmy[4])
        right = (year in YEARS and 1 <= first <= 31 and 1 <= second <= 31
                 and min(first, second) <= 12)
    else:
        return
    if right:
        _fix(document, word, text, outcome)
    else:
        _flag(document, word, outcome)


def _license_number(document: EditableDocument, word: _Word | None,
                    outcome: IdOutcome) -> None:
    """``NO3-12-345678`` -> ``N03-12-345678`` (a letter, then digits)."""
    if word is None or not _LICENSE_SHAPE.fullmatch(word.core.upper()):
        return
    core = word.core.upper()
    fixed = _letters(core[0]) + _digits(core[1:])
    if _LICENSE.fullmatch(fixed):
        _fix(document, word, fixed, outcome)
    else:
        _flag(document, word, outcome)


def _split_license(document: EditableDocument, words: list[_Word | None], i: int,
                   outcome: IdOutcome) -> None:
    """``N03-12-34 5678`` -> ``N03-12-345678``: a license number read in two pieces is
    joined when the pieces make one exactly (the reading of both stays in ``ai_from``)."""
    first, second = words[i], words[i + 1] if i + 1 < len(words) else None
    if (first is None or second is None or first.block != second.block
            or not _LICENSE_START.fullmatch(first.core.upper()) or first.tail
            or second.lead or not _DIGITS_SHAPE.fullmatch(second.core)):
        return
    joined = first.core.upper() + second.core
    fixed = _letters(joined[0]) + _digits(joined[1:])
    runs = document.blocks[first.block].runs
    between = runs[first.run + 1:second.run]
    if not _LICENSE.fullmatch(fixed) or any(run.text.strip() for run in between):
        return
    reading = "".join(run.text for run in runs[first.run:second.run + 1])
    _fix(document, first, fixed, outcome)
    runs[first.run].ai_from = reading
    for run in [*between, runs[second.run]]:
        run.text = ""
    words[i + 1] = None


def _block_and_lot(document: EditableDocument, words: list[_Word | None], i: int,
                   outcome: IdOutcome) -> None:
    """``87 L15 P2`` -> ``B7 L15 P2``: before a lot number, a block number starts with B."""
    block, lot = words[i], words[i + 1] if i + 1 < len(words) else None
    if (block is not None and lot is not None and _BLOCK.fullmatch(block.core)
            and _LOT.fullmatch(lot.core)):
        _fix(document, block, "B" + block.core[1:], outcome)


def _blood_type(document: EditableDocument, word: _Word | None, outcome: IdOutcome) -> None:
    """``0+`` -> ``O+``."""
    if word is None or not _BLOOD_SHAPE.fullmatch(word.core.upper()):
        return
    fixed = _letters(word.core)
    if fixed in BLOOD_TYPES:
        _fix(document, word, fixed, outcome)


def _cross_check(document: EditableDocument, words: list[_Word | None],
                 outcome: IdOutcome) -> None:
    """The printed document number and dates take the MRZ's values when they differ only
    by look-alikes (the number) or one digit (a date); a printed name one letter away from
    the MRZ's is highlighted, since the MRZ's names have no check digit."""
    rows = [w for w in words if w is not None and idcard.mrz_like(w.core)]
    found = idcard.repair_mrz([w.core for w in rows]) if len(rows) >= 2 else None
    if found is None or not found.valid:
        return
    fields = found.fields()
    in_mrz = {id(w) for w in rows}
    plain = [w for w in words if w is not None and id(w) not in in_mrz]
    number = fields["number"]
    for word in plain:
        core = word.core.upper()
        if (len(core) == len(number) and core != number and any(ch.isdigit() for ch in core)
                and all(a == b or frozenset((a, b)) in LOOKALIKES
                        for a, b in zip(core, number, strict=True))):
            _fix(document, word, number, outcome)
    for i in range(len(words) - 2):
        window = words[i:i + 3]
        if any(w is None or id(w) in in_mrz for w in window):
            continue
        day, month, year = window  # type: ignore[misc]
        if not (day.core.isdigit() and year.core.isdigit() and len(year.core) == 4
                and month.core.upper() in MONTHS):
            continue
        mm = f"{MONTHS.index(month.core.upper()) + 1:02d}"
        read = f"{year.core[2:]}{mm}{int(day.core):02d}"
        for value in (fields["birth"], fields["expiry"]):
            if value[2:4] == mm and sum(a != b for a, b in zip(read, value, strict=True)) == 1:
                _fix(document, day, value[4:6], outcome)
                _fix(document, year, year.core[:2] + value[0:2], outcome)
    names = [n for n in (fields["surname"] + " " + fields["given"]).split() if len(n) >= MIN_NAME]
    for word in plain:
        core = word.core.upper()
        if core.isalpha() and core not in names and any(distance(core, n) == 1 for n in names):
            _flag(document, word, outcome)
