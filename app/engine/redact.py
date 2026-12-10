"""Redacted copies: find what to black out, and black it out of the text.

``find`` looks through the reviewed text of each line read on a page for ID and contact
numbers (Philippine formats), e-mail addresses, birth dates on lines that say so, any other
long run of digits, and the names and words of the office's list. It only proposes: a
person ticks what is blacked out.

``redact_document`` makes the text of the redacted copy: every word under a black box
becomes a bar of the same length whatever the word (so its length is not given away), and
text typed where nothing was read is checked against the same patterns and list.
"""

from __future__ import annotations

import dataclasses
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.engine.correct.idfields import _LICENSE
from app.engine.document import Block, EditableDocument, Run
from app.engine.mirror_text import PageText, reviewed_text
from app.engine.ocr.base import OcrWord

BAR = "█" * 5  # what a blacked-out word becomes, whatever its length
PAD = 0.15          # boxes reach this share of the line height beyond the words

_SEP = r"[-\s]?"
_MONTHS = ("jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
           "sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
           "enero|pebrero|marso|abril|mayo|hunyo|hulyo|agosto|setyembre|oktubre|nobyembre|"
           "disyembre")
_DATE = re.compile(
    rf"\b(?:\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}|\d{{4}}[/.-]\d{{1,2}}[/.-]\d{{1,2}}|"
    rf"(?:{_MONTHS})\.?\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+(?:{_MONTHS})\.?,?\s+\d{{4}})\b",
    re.IGNORECASE)
_BIRTH = re.compile(r"birth|\bdob\b|kapanganakan|ipinanganak|nacimiento", re.IGNORECASE)

# most particular first: a stretch found by one is not looked at again
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("license", re.compile(_LICENSE.pattern)),
    ("phone", re.compile(r"(?<![\d-])(?:\+?63[\s-]?|0)9\d{2}[\s-]?\d{3}[\s-]?\d{4}(?![\d-])")),
    ("phone", re.compile(r"(?<![\d-])(?:\(0\d{1,2}\)|0\d{1,2}[\s-])\s?\d{3,4}[\s-]\d{4}"
                         r"(?![\d-])")),
    ("philsys", re.compile(rf"(?<![\d-])\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}}"
                           r"(?![\d-])")),
    ("tin", re.compile(r"(?<![\d-])\d{3}[-\s]\d{3}[-\s]\d{3}(?:[-\s]\d{3,5})?(?![\d-])")),
    ("crn", re.compile(rf"(?<![\d-])\d{{4}}{_SEP}\d{{7}}{_SEP}\d(?![\d-])")),
    ("philhealth", re.compile(rf"(?<![\d-])\d{{2}}{_SEP}\d{{9}}{_SEP}\d(?![\d-])")),
    ("sss", re.compile(rf"(?<![\d-])\d{{2}}{_SEP}\d{{7}}{_SEP}\d(?![\d-])")),
    ("pagibig", re.compile(rf"(?<![\d-])\d{{4}}{_SEP}\d{{4}}{_SEP}\d{{4}}(?![\d-])")),
    ("passport", re.compile(r"\b(?:[A-Z]\d{7}[A-Z]|[A-Z]{2}\d{7})\b")),
    ("number", re.compile(r"(?<![\d-])\d(?:[-\s]?\d){9,}(?![\d-])")),  # 10 digits or more
)
LABELS = ("email", "license", "phone", "philsys", "tin", "crn", "philhealth", "sss",
          "pagibig", "passport", "birth_date", "number", "list", "hand")


@dataclass(frozen=True)
class Found:
    """Words on one line of a page to black out, and why."""

    page: int
    words: tuple[int, ...]  # indices of the words read
    label: str              # one of LABELS
    text: str               # what was found (shown to the person, never stored or logged)


def _fold(text: str) -> str:
    """Lower case without accents, one character for one ("Peña" -> "pena")."""
    return "".join((unicodedata.normalize("NFD", ch)[:1] or ch).lower()[:1] or ch
                   for ch in text)


def term_patterns(terms: Iterable[str]) -> list[re.Pattern[str]]:
    """Whole-word patterns for the list (several words: any spaces between), on folded text."""
    out = []
    for term in terms:
        parts = [re.escape(_fold(p)) for p in term.split()]
        if parts:
            out.append(re.compile(r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)"))
    return out


def find_in_text(text: str, terms: Sequence[re.Pattern[str]] = (),
                 birth_line: bool = False) -> list[tuple[int, int, str]]:
    """(start, end, label) of what to black out in one line of text."""
    spans: list[tuple[int, int, str]] = []

    def free(start: int, end: int) -> bool:
        return all(end <= s or start >= e for s, e, _ in spans)

    for label, pattern in PATTERNS:
        for match in pattern.finditer(text):
            if free(*match.span()):
                spans.append((*match.span(), label))
    if birth_line or _BIRTH.search(text):
        for match in _DATE.finditer(text):
            if free(*match.span()):
                spans.append((*match.span(), "birth_date"))
    folded = _fold(text)
    for pattern in terms:
        for match in pattern.finditer(folded):
            if free(*match.span()):
                spans.append((*match.span(), "list"))
    return sorted(spans)


def _lines(words: Sequence[OcrWord], text: PageText) -> list[list[int]]:
    """Indices of the words read, line by line in reading order, with reviewed text."""
    lines: dict[tuple[int, int, int], list[int]] = {}
    for index, word in enumerate(words):
        placed = text.words.get(index)
        if placed is None or placed.absorbed or not placed.text.strip():
            continue
        lines.setdefault((word.block, word.par, word.line), []).append(index)
    return [sorted(line, key=lambda i: words[i].left) for line in lines.values()]


def find(document: EditableDocument, page_words: Mapping[int, Sequence[OcrWord]],
         terms: Iterable[str] = ()) -> list[Found]:
    """What to propose blacking out on each page (see the module notes)."""
    patterns = term_patterns(terms)
    out: list[Found] = []
    for page, text in sorted(reviewed_text(document, page_words).items()):
        words = page_words.get(page, ())
        for line in _lines(words, text):
            spans: list[tuple[int, int, int]] = []  # (start, end, word index)
            joined = ""
            for index in line:
                if joined:
                    joined += " "
                start = len(joined)
                joined += text.words[index].text.strip()
                spans.append((start, len(joined), index))
            for start, end, label in find_in_text(joined, patterns):
                hit = tuple(i for s, e, i in spans if s < end and e > start)
                if hit:
                    out.append(Found(page, hit, label, joined[start:end]))
    return out


def box_of(words: Sequence[OcrWord], indices: Iterable[int]) -> tuple[int, int, int, int]:
    """One box over the given words, a little larger than they are."""
    chosen = [words[i] for i in indices]
    left = min(w.left for w in chosen)
    top = min(w.top for w in chosen)
    right = max(w.left + w.width for w in chosen)
    bottom = max(w.top + w.height for w in chosen)
    pad = max(2, round((bottom - top) * PAD))
    return (max(0, left - pad), max(0, top - pad), right - left + 2 * pad,
            bottom - top + 2 * pad)


# --------------------------------------------------------------------------- the text
def _black_out(text: str, patterns: Sequence[re.Pattern[str]]) -> tuple[str, int]:
    """``text`` with what ``find_in_text`` finds turned into bars; how many."""
    spans = find_in_text(text, patterns)
    for start, end, _ in reversed(spans):
        text = text[:start] + BAR + text[end:]
    return text, len(spans)


def _ref(ref: str | None) -> tuple[int, int] | None:
    if not ref or ":" not in ref:
        return None
    page, _, index = ref.partition(":")
    try:
        return int(page), int(index)
    except ValueError:
        return None


def _runs(runs: list[Run], covered: set[tuple[int, int]],
          patterns: Sequence[re.Pattern[str]]) -> tuple[list[Run], int]:
    out: list[Run] = []
    count = 0
    previous: tuple[int, int] | None = None
    for run in runs:
        where = _ref(run.ref)
        if where is not None and where in covered:
            if where != previous:  # one bar for a word split into several runs
                out.append(Run(BAR, ref=run.ref))
                count += 1
            previous = where
            continue
        previous = where
        text, found = _black_out(run.text, patterns)
        count += found
        out.append(dataclasses.replace(run, text=text, weak=False, ai_from=None))
    return out, count


def _cell(cell: str, refs: Sequence[str], covered: set[tuple[int, int]],
          page_words: Mapping[int, Sequence[OcrWord]],
          patterns: Sequence[re.Pattern[str]]) -> tuple[str, int]:
    where = [w for w in (_ref(r) for r in refs) if w is not None
             and w[1] < len(page_words.get(w[0], ()))]
    hidden = [w in covered for w in where]
    if not any(hidden):
        return _black_out(cell, patterns)
    tokens = cell.split()
    read = [page_words[p][i].text for p, i in where]
    dark = [False] * len(tokens)
    matcher = SequenceMatcher(None, read, tokens, autojunk=False)
    lined_up = False
    for op, a0, a1, b0, b1 in matcher.get_opcodes():
        if op in ("equal", "replace"):
            lined_up = True
            if op == "equal":
                for i, j in zip(range(a0, a1), range(b0, b1), strict=True):
                    dark[j] = hidden[i]
            elif any(hidden[a0:a1]):
                dark[b0:b1] = [True] * (b1 - b0)
    if not lined_up:  # the cell no longer matches what was read: all of it goes
        return BAR, 1
    text = " ".join(BAR if d else t for t, d in zip(tokens, dark, strict=True))
    text, found = _black_out(text, patterns)
    return text, found + sum(dark)


def redact_document(document: EditableDocument, covered: Iterable[str],
                    page_words: Mapping[int, Sequence[OcrWord]],
                    terms: Iterable[str] = ()) -> tuple[EditableDocument, int]:
    """The text of a redacted copy and how many stretches were blacked out.

    ``covered`` holds the refs ("page:index") of words under black boxes. Pictures cut from
    pages that have black boxes are left out: where a picture was cut is not kept, so it
    cannot be checked against the boxes.
    """
    hidden = {w for ref in covered if (w := _ref(ref)) is not None}
    marked_pages = {page for page, _ in hidden}
    patterns = term_patterns(terms)
    blocks: list[Block] = []
    count = 0
    for block in document.blocks:
        if block.page in marked_pages and (block.kind == "picture" or block.pictures):
            if block.kind == "picture":
                continue
            block = dataclasses.replace(block, pictures=[])
        if block.kind == "table":
            rows = []
            for r, row in enumerate(block.rows):
                cells = []
                for c, cell in enumerate(row):
                    refs = (block.cell_refs[r][c] if r < len(block.cell_refs)
                            and c < len(block.cell_refs[r]) else [])
                    text, found = _cell(cell, refs, hidden, page_words, patterns)
                    if not refs and block.page in marked_pages:  # older records: by word
                        words = {_fold(page_words[p][i].text) for p, i in hidden
                                 if p == block.page and i < len(page_words.get(p, ()))}
                        tokens = text.split()
                        darker = [BAR if _fold(t) in words else t for t in tokens]
                        found += sum(a != b for a, b in zip(darker, tokens, strict=True))
                        text = " ".join(darker)
                    cells.append(text)
                    count += found
                rows.append(cells)
            blocks.append(dataclasses.replace(block, rows=rows))
            continue
        runs, found = _runs(block.runs, hidden, patterns)
        count += found
        blocks.append(dataclasses.replace(block, runs=runs))
    return dataclasses.replace(document, blocks=blocks), count
