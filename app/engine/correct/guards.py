"""Guard rails: the last check before any automatic change is kept.

A change must be one word, close to the OCR reading, and never a different spelling of the
same word in other letter case. Anything with digits may only swap characters OCR mixes up
(O/o and 0, I/l/| and 1, S and 5, ...) and keeps its length, so a number can never gain or
lose a digit.

A word cut off at the edge of a photo may instead gain letters, but only on the cut side
and at most ``CUT_LETTERS`` of them (:func:`completes`).
"""

from __future__ import annotations

LOOKALIKES = frozenset(frozenset(pair) for pair in (
    ("O", "0"), ("o", "0"), ("D", "0"), ("Q", "0"), ("I", "1"), ("l", "1"), ("|", "1"),
    ("i", "1"), ("S", "5"), ("s", "5"), ("B", "8"), ("Z", "2"), ("z", "2"), ("G", "6"),
    ("b", "6"), ("g", "9"), ("q", "9")))
CUT_LETTERS = 2  # letters a word cut off at the edge of a photo may get back, at most


def distance(a: str, b: str) -> int:
    """Levenshtein edit distance."""
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def max_distance(word: str) -> int:
    """How far a change may move from the OCR reading: about one character in three."""
    return max(1, len(word) // 3)


def acceptable(ocr: str, answer: str) -> bool:
    """True if replacing the OCR reading ``ocr`` with ``answer`` is a small, plausible fix."""
    if not answer or answer == ocr or any(ch.isspace() for ch in answer):
        return False
    if answer.lower() == ocr.lower():
        return False  # letter case alone is not a misreading worth changing
    if any(ch.isdigit() for ch in ocr + answer):
        if len(answer) != len(ocr):
            return False
        return all(a == b or frozenset((a, b)) in LOOKALIKES
                   for a, b in zip(ocr, answer, strict=True))
    return distance(ocr.lower(), answer.lower()) <= max_distance(ocr)


def completes(ocr: str, answer: str, cut: str) -> bool:
    """True if ``answer`` is the cut-off reading ``ocr`` with up to ``CUT_LETTERS`` letters
    put back on the side that ran off the photo (``cut``: "start" or "end"). The letter right
    at the edge, half cut away, may also have been misread ("JMBER" -> "NUMBER")."""
    o, a = ocr.lower(), answer.lower()
    added = len(a) - len(o)
    if len(o) < 3 or not (o.isalpha() and a.isalpha()) or not 1 <= added <= CUT_LETTERS:
        return False
    if cut == "end":
        o, a = o[::-1], a[::-1]
    elif cut != "start":
        return False
    return a.endswith(o) or (added == 1 and a.endswith(o[1:]))
