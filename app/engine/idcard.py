"""ID cards and passports: which kind of ID a page is, and its machine-readable zone (MRZ).

An ID page is read without the form clean-up (the pattern printed behind its text is not a
form's fill-in lines). A passport's MRZ, the two rows of capitals, digits and ``<`` at the
bottom, is read again row by row with only those characters allowed, then repaired with
its check digits (ICAO Doc 9303): a character in a place that must be a digit and looks
like one (``O`` for ``0``) is swapped, and the remaining doubtful characters are tried
until every check digit agrees. When they cannot be made to agree nothing is guessed: the
rows stay as read, shown unsure.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

import cv2
import numpy as np

from app.engine.ocr.base import OcrEngine, OcrWord

MRZ_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<"
MRZ_LANGUAGE = "eng"
DIGITS = "0123456789"
# characters the reader confuses, by what the place in the MRZ must hold
DIGIT_FOR = {"O": "0", "Q": "0", "D": "0", "U": "0", "I": "1", "L": "1", "T": "1", "Z": "2",
             "S": "5", "G": "6", "B": "8", "A": "4"}
LETTER_FOR = {"0": "O", "1": "I", "2": "Z", "4": "A", "5": "S", "6": "G", "8": "B"}
SEX_FOR = {"H": "M", "N": "M", "W": "M", "E": "F", "P": "F", "K": "<"}
MAX_TRIES = 4096        # combinations of doubtful characters tried before giving up
# what a change costs when choosing between versions that pass the check digits
LIKELY = frozenset(frozenset(p) for p in (("O", "0"), ("D", "0"), ("Q", "0"), ("I", "1"),
                                          ("L", "1"), ("B", "8"), ("S", "5"), ("Z", "2"),
                                          ("G", "6")))
LIKELY_SWAP = 0.6       # a common look-alike (O for 0)
SWAP = 1.0              # any other swap
RUN_EDIT = 0.5          # a character added to or dropped from a run of the same character
EDIT = 1.5              # any other added or dropped character
TIE = 0.25              # versions closer than this are too close to choose between
LONE = 0.4              # a lone letter among digits in a number, or a lone digit among letters
MAX_LENGTHS = 600       # versions of the rows' lengths tried (one character added or dropped)
MRZ_ROW_HEIGHT = 48     # px: an MRZ row is enlarged to about this height before reading
SURE = 96.0             # confidence given to MRZ rows whose check digits all agree
UNSURE = 40.0           # ... and to rows that could not be made to agree (shown yellow)
MAX_CARD_WORDS = 160    # a page with more words than this is not an ID card
SHORT_PAGE = 100        # words: on a page this short an ID's title alone says what it is
FILLER_LOOKALIKES = "CEKLSXZ"  # letters a filler < is misread as

# what each place of each row may hold: A letter or <, N letter, digit or <, D digit,
# C check digit, c check digit or < (over data that is all <), S sex (M, F, X or <)
_TD3 = ("A" * 44,
        "N" * 9 + "C" + "AAA" + "D" * 6 + "C" + "S" + "D" * 6 + "C" + "N" * 14 + "c" + "C")
_TD2 = ("A" * 36,
        "N" * 9 + "C" + "AAA" + "D" * 6 + "C" + "S" + "D" * 6 + "C" + "N" * 7 + "C")
_TD1 = ("AAAAA" + "N" * 9 + "C" + "N" * 15,
        "D" * 6 + "C" + "S" + "D" * 6 + "C" + "AAA" + "N" * 11 + "C",
        "A" * 30)
Span = tuple[int, int, int]  # (row, start, end)


@dataclass(frozen=True)
class MrzFormat:
    """The rows' layout and which stretches each check digit covers."""

    name: str
    rows: tuple[str, ...]
    checks: tuple[tuple[tuple[Span, ...], tuple[int, int]], ...]  # (data, check place)
    names_row: int

    @property
    def length(self) -> int:
        """Characters per row."""
        return len(self.rows[0])


TD3 = MrzFormat("TD3", _TD3, (
    (((1, 0, 9),), (1, 9)), (((1, 13, 19),), (1, 19)), (((1, 21, 27),), (1, 27)),
    (((1, 28, 42),), (1, 42)), (((1, 0, 10), (1, 13, 20), (1, 21, 43)), (1, 43))), 0)
TD2 = MrzFormat("TD2", _TD2, (
    (((1, 0, 9),), (1, 9)), (((1, 13, 19),), (1, 19)), (((1, 21, 27),), (1, 27)),
    (((1, 0, 10), (1, 13, 20), (1, 21, 35)), (1, 35))), 0)
TD1 = MrzFormat("TD1", _TD1, (
    (((0, 5, 14),), (0, 14)), (((1, 0, 6),), (1, 6)), (((1, 8, 14),), (1, 14)),
    (((0, 5, 30), (1, 0, 7), (1, 8, 15), (1, 18, 29)), (1, 29))), 2)


@dataclass(frozen=True)
class Mrz:
    """The repaired rows and whether every check digit agrees."""

    format: MrzFormat
    rows: tuple[str, ...]
    valid: bool
    changed: int  # characters changed from the reading

    def fields(self) -> dict[str, str]:
        """Document number, nationality, birth and expiry (YYMMDD), sex, surname, given
        names. Filler ``<`` is removed; names use spaces."""
        rows = self.rows
        if self.format.name == "TD1":
            number, nationality = rows[0][5:14], rows[1][15:18]
            birth, sex, expiry = rows[1][0:6], rows[1][7], rows[1][8:14]
        else:
            number, nationality = rows[1][0:9], rows[1][10:13]
            birth, sex, expiry = rows[1][13:19], rows[1][20], rows[1][21:27]
        names = rows[self.format.names_row]
        names = names[5:] if self.format.name != "TD1" else names
        surname, _, given = names.partition("<<")
        return {"number": number.strip("<"), "nationality": nationality.strip("<"),
                "birth": birth, "sex": sex.strip("<"), "expiry": expiry,
                "surname": surname.replace("<", " ").strip(),
                "given": given.replace("<", " ").strip()}


def check_digit(text: str) -> str:
    """ICAO 9303 check digit: values 0-9, A=10..Z=35, < = 0, weights 7, 3, 1."""
    total = 0
    for i, ch in enumerate(text):
        value = int(ch) if ch.isdigit() else ord(ch) - 55 if ch.isalpha() else 0
        total += value * (7, 3, 1)[i % 3]
    return str(total % 10)


def checks_pass(fmt: MrzFormat, rows: Sequence[str]) -> bool:
    """True when every check digit of the rows agrees with its data."""
    for spans, (row, place) in fmt.checks:
        data = "".join(rows[r][a:b] for r, a, b in spans)
        found = rows[row][place]
        if found == check_digit(data):
            continue
        if not (found == "<" and fmt.rows[row][place] == "c" and set(data) == {"<"}):
            return False
    return True


def mrz_like(text: str) -> bool:
    """A long run of MRZ characters holding at least one ``<``."""
    core = text.strip().upper()
    return len(core) >= 15 and "<" in core and all(ch in MRZ_CHARS for ch in core)


def repair_mrz(rows: Sequence[str], page: Sequence[str] = ()) -> Mrz | None:
    """The MRZ rows with look-alikes swapped where the place demands it and doubtful
    characters settled by the check digits; ``valid`` only when all of them agree and one
    version is clearly the likeliest. When versions tie, the one whose document number is
    also printed on the page (``page``: its other words) wins. None when the rows fit no
    MRZ format."""
    rows = [re.sub(r"\s+", "", row.upper()) for row in rows if row.strip()]
    fmt = _format_of(rows)
    if fmt is None:
        return None
    rows = rows[-len(fmt.rows):]
    printed = {re.sub(r"[^A-Z0-9]", "", word.upper()) for word in page}
    fitted = [_names_row(row, fmt.length, printed) if pattern == "A" * fmt.length else row
              for row, pattern in zip(rows, fmt.rows, strict=True)]
    candidates = _lengths(fitted, fmt)
    limit = MAX_TRIES if len(candidates) == 1 else MAX_TRIES // 64
    solutions: dict[tuple[str, ...], float] = {}
    fallback: tuple[tuple[str, ...], float] | None = None
    for candidate, cost in candidates:
        base, forced, doubtful = _prepare(fmt, candidate)
        if fallback is None or cost + forced < fallback[1]:
            fallback = (base, cost + forced)
        for joined, extra in _search(fmt, base, doubtful, limit):
            total = cost + forced + extra + _shape_cost(fmt, joined)
            solutions[joined] = min(solutions.get(joined, total), total)
    assert fallback is not None
    ranked = sorted(solutions.items(), key=lambda item: item[1])
    close = [rows for rows, cost in ranked if cost - ranked[0][1] < TIE] if ranked else []
    if len(close) > 1:
        printed = {re.sub(r"[^A-Z0-9]", "", word.upper()) for word in page}
        close = [rows for rows in close if Mrz(fmt, rows, True, 0).fields()["number"]
                 in printed]
    if len(close) != 1:
        return Mrz(fmt, fallback[0], False, round(fallback[1]))
    return Mrz(fmt, close[0], True, round(solutions[close[0]]))


def _format_of(rows: list[str]) -> MrzFormat | None:
    if len(rows) >= 3 and all(abs(len(r) - 30) <= 3 for r in rows[-3:]):
        return TD1
    if len(rows) >= 2:
        length = max(len(r) for r in rows[-2:])
        if abs(length - 44) <= 4:
            return TD3
        if abs(length - 36) <= 3:
            return TD2
    return None


def _names_row(row: str, length: int, printed: set[str] = frozenset()) -> str:
    """Digits read as letters, everything after the names' filler made filler, and a lone
    letter that filler is often misread as (``CLARA<X<<<``) made filler too, unless the
    page prints that letter as a word of its own (an initial)."""
    row = "".join(LETTER_FOR.get(ch, ch) for ch in row)
    filler = re.search(r"<{3,}", row[5:])
    if filler:
        row = row[:5 + filler.start()] + "<" * (length - 5 - filler.start())
    lone = re.search(r"<([A-Z])<{3,}$", row[:length].ljust(length, "<"))
    if lone and lone[1] in FILLER_LOOKALIKES and lone[1] not in printed:
        row = row[:lone.start(1)] + "<" + row[lone.end(1):]
    return row[:length].ljust(length, "<")


def _lengths(rows: list[str], fmt: MrzFormat) -> list[tuple[list[str], float]]:
    """Each row brought to the right length, with what that cost: as read (0), or with
    one character added or dropped. A filler ``<`` lost from or added to a run of them
    is the likeliest, so that costs less."""
    options: list[list[tuple[str, float]]] = []
    for row, pattern in zip(rows, fmt.rows, strict=True):
        if len(row) == fmt.length:
            options.append([(row, 0.0)])
        elif len(row) == fmt.length - 1:
            added: dict[str, float] = {}
            for i in range(fmt.length):
                for ch in _lost(pattern[i]):
                    same = ch == "<" and "<" in row[max(0, i - 1):i + 1]
                    text = row[:i] + ch + row[i:]
                    added[text] = min(added.get(text, 9.0), RUN_EDIT if same else EDIT)
            options.append(list(added.items()))
        elif len(row) == fmt.length + 1:
            dropped: dict[str, float] = {}
            for i in range(len(row)):
                same = row[i] == "<" and "<" in row[max(0, i - 1):i] + row[i + 1:i + 2]
                text = row[:i] + row[i + 1:]
                dropped[text] = min(dropped.get(text, 9.0), RUN_EDIT if same else EDIT)
            options.append(list(dropped.items()))
        elif len(row) < fmt.length:
            options.append([(row.ljust(fmt.length, "<"), 0.0)])
        else:
            options.append([(row[:fmt.length], 0.0)])
    combos = itertools.islice(itertools.product(*options), MAX_LENGTHS)
    return [([text for text, _ in combo], sum(cost for _, cost in combo)) for combo in combos]


def _lost(kind: str) -> str:
    """What a character dropped at a place of this kind may have been."""
    return DIGITS if kind in "DCc" else "MF<" if kind == "S" else "<"


def _shape_cost(fmt: MrzFormat, rows: Sequence[str]) -> float:
    """Letters and digits may mix in a number, but a lone letter between two digits
    (``9B9``) or a lone digit between two letters is unlikely."""
    cost = 0.0
    for row, pattern in zip(rows, fmt.rows, strict=True):
        for i in range(1, len(row) - 1):
            if pattern[i] != "N":
                continue
            a, ch, b = row[i - 1], row[i], row[i + 1]
            if (ch.isalpha() and a.isdigit() and b.isdigit()) or (
                    ch.isdigit() and a.isalpha() and b.isalpha()):
                cost += LONE
    return cost


def _swap_cost(a: str, b: str) -> float:
    """How unlikely it is that ``b`` was read as ``a``."""
    return LIKELY_SWAP if frozenset((a, b)) in LIKELY else SWAP


def _choices(ch: str, kind: str) -> list[str]:
    """What the character read at a place of this kind may really be (first: the likeliest)."""
    if kind in "DCc":
        if ch.isdigit() or (kind == "c" and ch == "<"):
            return [ch]
        return [DIGIT_FOR[ch]] if ch in DIGIT_FOR else list(DIGITS)
    if kind == "A":
        return [ch] if ch.isalpha() or ch == "<" else [LETTER_FOR.get(ch, "<")]
    if kind == "S":
        return [ch] if ch in "MFX<" else [SEX_FOR[ch]] if ch in SEX_FOR else ["M", "F", "<"]
    alternatives = [ch]  # "N": letters and digits both allowed, look-alikes are doubtful
    for table in (DIGIT_FOR, LETTER_FOR):
        if ch in table:
            alternatives.append(table[ch])
    return alternatives


Doubtful = list[tuple[int, int, list[str]]]


def _prepare(fmt: MrzFormat, rows: list[str]) -> tuple[tuple[str, ...], float, Doubtful]:
    """The rows with the sure swaps made (a letter where only a digit can be), what those
    cost, and the places still in doubt with what each may be."""
    sure = [list(row) for row in rows]
    doubtful: Doubtful = []
    cost = 0.0
    for r, (row, pattern) in enumerate(zip(rows, fmt.rows, strict=True)):
        for i, (ch, kind) in enumerate(zip(row, pattern, strict=True)):
            choices = _choices(ch, kind)
            if len(choices) == 1 and choices[0] != ch:
                sure[r][i] = choices[0]
                cost += _swap_cost(ch, choices[0])
            elif len(choices) > 1:
                if choices[0] != ch:  # several digits fit a place read as a non-digit
                    cost += SWAP
                doubtful.append((r, i, choices))
    return tuple("".join(row) for row in sure), cost, doubtful


def _search(fmt: MrzFormat, base: tuple[str, ...], doubtful: Doubtful, limit: int
            ) -> list[tuple[tuple[str, ...], float]]:
    """Every version of ``base`` (doubtful places tried) whose check digits all agree, with
    the cost of its swaps. Each check digit's own stretch is tried on its own first and
    only the versions that pass it are combined, so a row with many look-alikes stays
    quick; nothing is returned when even that is too many to try."""
    groups: dict[int, Doubtful] = {}
    for place in doubtful:
        groups.setdefault(_own_check(fmt, place[0], place[1]), []).append(place)
    passing: list[list[tuple[list[tuple[int, int, str]], float]]] = []
    for check, places in groups.items():
        tries = 1
        for _, _, choices in places:
            tries *= len(choices)
        if tries > limit:
            return [(base, 0.0)] if checks_pass(fmt, base) else []
        options = []
        for pick in itertools.product(*[range(len(c)) for _, _, c in places]):
            change = [(r, i, choices[n]) for (r, i, choices), n in zip(places, pick, strict=True)]
            cost = sum(_swap_cost(choices[0], choices[n])
                       for (_, _, choices), n in zip(places, pick, strict=True) if n)
            if check < 0 or _passes(fmt, check, _apply(base, change)):
                options.append((change, cost))
        if not options:
            return []
        passing.append(sorted(options, key=lambda option: option[1])[:limit])
    found = []
    for combo in itertools.islice(itertools.product(*passing), limit * 4):
        joined = _apply(base, [c for change, _ in combo for c in change])
        if checks_pass(fmt, joined):
            found.append((joined, sum(cost for _, cost in combo)))
    return found


def _own_check(fmt: MrzFormat, row: int, place: int) -> int:
    """The check (not the composite one) whose stretch or digit holds this place, or -1."""
    for n, (spans, (check_row, check_place)) in enumerate(fmt.checks[:-1]):
        if (row, place) == (check_row, check_place) or any(
                r == row and a <= place < b for r, a, b in spans):
            return n
    return -1


def _passes(fmt: MrzFormat, check: int, rows: Sequence[str]) -> bool:
    spans, (row, place) = fmt.checks[check]
    data = "".join(rows[r][a:b] for r, a, b in spans)
    found = rows[row][place]
    return found == check_digit(data) or (
        found == "<" and fmt.rows[row][place] == "c" and set(data) == {"<"})


def _apply(base: Sequence[str], change: list[tuple[int, int, str]]) -> tuple[str, ...]:
    rows = [list(row) for row in base]
    for r, i, ch in change:
        rows[r][i] = ch
    return tuple("".join(row) for row in rows)


# --- which kind of ID ----------------------------------------------------------------

_PASSPORT = ("PASSPORT", "PASAPORTE")
_LICENSE = ("DRIVER'S LICENSE", "DRIVERS LICENSE", "DRIVER LICENSE", "LICENSE NO",
            "AGENCY CODE")
_CARD = ("DATE OF BIRTH", "SEX", "NATIONALITY", "BLOOD TYPE", "SIGNATURE", "ID NO",
         "ADDRESS", "EXPIRATION", "VALID UNTIL", "CIVIL STATUS")


def kind_of(texts: Sequence[str], form: bool = False) -> str | None:
    """"passport", "license", "card" or None for an ordinary page, from its words in
    reading order. A page with an MRZ is a passport (or an ID card with one); otherwise a
    page with a form's fill-in lines (``form``) or many words is never an ID. An ID needs
    its title (on a short page that is enough: the small field labels are often misread),
    or its title plus two of the usual fields, or four of them."""
    if not texts:
        return None
    if any(mrz_like(t) for t in texts):
        return "passport"
    if len(texts) > MAX_CARD_WORDS or form:
        return None
    joined = " ".join(" ".join(texts).upper().replace("’", "'").split())

    def has(keys: Sequence[str]) -> int:
        return sum(1 for k in keys if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", joined))

    fields = has(_CARD)
    enough = 0 if len(texts) <= SHORT_PAGE else 2
    if has(_PASSPORT) and fields >= enough:
        return "passport"
    if has(_LICENSE) and fields >= enough:
        return "license"
    return "card" if fields >= 4 else None


# --- reading the MRZ on the page -----------------------------------------------------


def mrz_rows(words: Sequence[OcrWord]) -> list[list[int]]:
    """Indices of the words on each MRZ row, top to bottom: the rows holding an MRZ-like
    word, and the rows next to them whose text is mostly MRZ characters (a row read in
    pieces has no long run with a ``<``). At most three rows."""
    seeds = [w for w in words if mrz_like(w.text)]
    if not seeds:
        return []
    size = float(np.median([w.height for w in seeds]))
    rows: list[list[int]] = []
    for i in sorted(range(len(words)), key=lambda i: _centre(words[i])):
        if rows and abs(_centre(words[i]) - _centre(words[rows[-1][-1]])) < size * 0.5:
            rows[-1].append(i)
        else:
            rows.append([i])
    marked = [k for k, row in enumerate(rows) if any(mrz_like(words[i].text) for i in row)]
    first, last = min(marked), max(marked)
    while last + 1 < len(rows) and last - first < 2 and _mrz_row(words, rows[last],
                                                                rows[last + 1], size):
        last += 1
    while first > 0 and last - first < 2 and _mrz_row(words, rows[first], rows[first - 1],
                                                      size):
        first -= 1
    return rows[first:last + 1][-3:]


def _centre(word: OcrWord) -> float:
    return word.top + word.height / 2


def _mrz_row(words: Sequence[OcrWord], beside: list[int], row: list[int], size: float) -> bool:
    """A row right next to an MRZ row whose text is mostly MRZ characters."""
    gap = abs(_centre(words[row[0]]) - _centre(words[beside[0]]))
    text = "".join(words[i].text for i in row).upper()
    fits = sum(ch in MRZ_CHARS for ch in text)
    return gap < size * 3 and len(text) >= 20 and fits >= 0.85 * len(text)


def read_mrz(engine: OcrEngine, images: Sequence[np.ndarray], words: list[OcrWord],
             language: str = MRZ_LANGUAGE) -> tuple[list[OcrWord], Mrz | None]:
    """``words`` with the MRZ rows read again and repaired, and the MRZ found (None when
    the page has none). ``images`` are versions of the page the words were read from
    (greyscale first: thresholding can break the small MRZ letters); the first whose rows
    pass every check digit is used, else the first reading if that passes. ``language`` is
    the model the rows are read with."""
    rows = mrz_rows(words)
    if len(rows) < 2:
        return words, None
    left = min(words[i].left for row in rows for i in row)
    right = max(words[i].right for row in rows for i in row)
    height = int(np.median([words[i].height for row in rows for i in row]))
    shape = images[0].shape
    left, right = max(0, left - 2 * height), min(shape[1], right + 2 * height)
    boxes = []
    for row in rows:
        top = min(words[i].top for i in row)
        bottom = max(words[i].bottom for i in row)
        pad = max(2, (bottom - top) // 3)
        y0, y1 = max(0, top - pad), min(shape[0], bottom + pad)
        boxes.append((left, y0, right - left, y1 - y0))
    page = [w.text for i, w in enumerate(words) if not any(i in row for row in rows)]
    found: Mrz | None = None
    for image in images:
        readings = [_read_row(engine, image[y:y + h, x:x + w], language)
                    for x, y, w, h in boxes]
        attempt = repair_mrz(readings, page)
        if attempt is not None and (found is None or (attempt.valid and not found.valid)):
            found = attempt
        if found is not None and found.valid:
            break
    if found is None or not found.valid:  # the first reading may have done better
        first = repair_mrz([" ".join(words[i].text for i in sorted(row, key=lambda i:
                                                                   words[i].left))
                            for row in rows], page)
        if first is not None and (found is None or first.valid):
            found = first
    if found is None:
        return words, None
    count = len(found.rows)
    rows, boxes = rows[-count:], boxes[-count:]
    taken = {i for row in rows for i in row}
    # each row becomes one word, in the place (and Tesseract line) of the row's first word
    firsts = {min(row): k for k, row in enumerate(rows)}
    conf = SURE if found.valid else UNSURE
    out = []
    for i, word in enumerate(words):
        if i in firsts:
            x, y, w, h = boxes[firsts[i]]
            out.append(replace(word, text=found.rows[firsts[i]], left=x, top=y, width=w,
                               height=h, conf=conf, cut="", at_edge=False))
        elif i not in taken:
            out.append(word)
    return out, found


def _read_row(engine: OcrEngine, crop: np.ndarray, language: str) -> str:
    if crop.size == 0:
        return ""
    gray = crop if crop.ndim == 2 else cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    scale = MRZ_ROW_HEIGHT / max(1, gray.shape[0])
    if scale > 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.copyMakeBorder(gray, 12, 12, 12, 12, cv2.BORDER_REPLICATE)
    word = engine.read_line(gray, language, charset=MRZ_CHARS)
    return word.text.replace(" ", "") if word else ""
