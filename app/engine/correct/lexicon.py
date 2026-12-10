"""Word lists: read from Tesseract's own language files, plus words added at run time.

A ``.traineddata`` file is a small archive of components. Tesseract 4+ keeps its word list
for the LSTM reader as a compressed letter graph (a "DAWG") over the LSTM character set.
This module reads that graph and lists the words; no Tesseract tools are needed.
"""

from __future__ import annotations

import logging
import math
import re
import struct
from collections.abc import Iterable
from pathlib import Path

log = logging.getLogger(__name__)

LSTM_SYSTEM_DAWG = 19   # TessdataType enum in tesseract's tessdatamanager.h
LSTM_UNICHARSET = 21
DAWG_MAGIC = 42
_MARKER, _BACKWARD, _WORD_END = 1, 2, 4
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
SINGLE_LETTER_WORDS = ("a", "i", "o")


class LexiconError(ValueError):
    """A language file could not be read as expected."""


def _components(data: bytes) -> dict[int, bytes]:
    if len(data) < 4:
        raise LexiconError("file too short")
    count = struct.unpack_from("<i", data, 0)[0]
    if not 0 < count < 64 or len(data) < 4 + 8 * count:
        raise LexiconError("not a traineddata file")
    offsets = struct.unpack_from(f"<{count}q", data, 4)
    present = sorted((o, i) for i, o in enumerate(offsets) if o >= 0)
    parts = {}
    for n, (offset, index) in enumerate(present):
        end = present[n + 1][0] if n + 1 < len(present) else len(data)
        parts[index] = data[offset:end]
    return parts


def _unichars(blob: bytes) -> list[str]:
    lines = blob.decode("utf-8").splitlines()
    size = int(lines[0])
    chars = []
    for line in lines[1:size + 1]:
        token = line.split(" ")[0]
        chars.append(" " if token == "NULL" else token)
    return chars


def _dawg_words(blob: bytes, chars: list[str]) -> list[str]:
    magic, size, edge_count = struct.unpack_from("<hii", blob, 0)
    if magic != DAWG_MAGIC or size <= 0 or len(blob) < 10 + 8 * edge_count:
        raise LexiconError("bad word graph")
    edges = struct.unpack_from(f"<{edge_count}Q", blob, 10)
    flag_start = math.ceil(math.log(size + 1.0) / math.log(2.0))
    next_start = flag_start + 3
    letter_mask = (1 << flag_start) - 1
    words: list[str] = []
    stack = [(0, "")]
    while stack:
        edge, prefix = stack.pop()
        while edge < edge_count:
            record = edges[edge]
            flags = (record >> flag_start) & 7
            if flags & _BACKWARD:
                break
            letter = record & letter_mask
            word = prefix + (chars[letter] if letter < len(chars) else "")
            if flags & _WORD_END:
                words.append(word)
            following = record >> next_start
            if following:
                stack.append((following, word))
            if flags & _MARKER:
                break
            edge += 1
    return words


def read_traineddata_words(path: Path) -> list[str]:
    """Words of the LSTM word list inside a ``.traineddata`` file ([] if it has none)."""
    parts = _components(Path(path).read_bytes())
    if LSTM_SYSTEM_DAWG not in parts or LSTM_UNICHARSET not in parts:
        return []
    try:
        return _dawg_words(parts[LSTM_SYSTEM_DAWG], _unichars(parts[LSTM_UNICHARSET]))
    except (struct.error, IndexError, UnicodeDecodeError, ValueError) as exc:
        raise LexiconError(str(exc)) from exc


def word_core(token: str) -> str | None:
    """The word in a token if it is a plain word (letters, inner hyphens), else None."""
    token = token.strip(".,;:!?()[]\"'“”‘’")
    return token if len(token) > 1 and _WORD.fullmatch(token) else None


class Lexicon:
    """Known words, looked up without regard to case; keeps how each word is written."""

    def __init__(self, words: Iterable[str] = ()) -> None:
        self._forms: dict[str, set[str]] = {w: {w} for w in SINGLE_LETTER_WORDS}
        self.add(words)

    def add(self, words: Iterable[str]) -> None:
        """Add plain words; anything with digits or symbols is ignored."""
        for word in words:
            if len(word) > 1 and _WORD.fullmatch(word):
                self._forms.setdefault(word.lower(), set()).add(word)

    def include(self, other: Lexicon) -> None:
        """Add every word of ``other``, with how it is written there."""
        for key, forms in other._forms.items():
            self._forms.setdefault(key, set()).update(forms)

    def __contains__(self, word: str) -> bool:
        return word.lower() in self._forms

    def __len__(self) -> int:
        return len(self._forms)

    def forms(self, word: str) -> set[str]:
        """How a word is written in the lists (e.g. {"Isidro"} for a name)."""
        return self._forms.get(word.lower(), set())

    @classmethod
    def from_tessdata(cls, tessdata: Path | None, languages: Iterable[str]) -> Lexicon:
        """Word lists of the given languages (missing or unreadable files are skipped)."""
        lexicon = cls()
        if tessdata is None:
            return lexicon
        for language in languages:
            path = Path(tessdata) / f"{language}.traineddata"
            if not path.is_file():
                continue
            try:
                lexicon.add(read_traineddata_words(path))
            except (OSError, LexiconError):
                log.warning("Word list of %s could not be read", language)
        return lexicon
