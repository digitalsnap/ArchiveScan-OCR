"""What the loupe shows without opening a record: a page, the words still to check on it, and
where searched words stand on the scan. Read-only; nothing here changes or logs a record."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from app.data.models import HAS_TEXT_STATUSES, Page
from app.engine.ocr.base import OcrWord
from app.services.document_service import DocumentService

MAX_PLACES = 60        # places kept for one record; nobody steps through more
MAX_PAGES_SEARCHED = 80
Box = tuple[int, int, int, int]  # left, top, width, height in the page picture's pixels
_TOKEN = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class Place:
    """One word on one page (``page`` counts from 0)."""

    page: int
    box: Box


@dataclass(frozen=True)
class Glance:
    """One page of a record and what is left to check."""

    page: Page | None
    pages: int
    to_check: int = 0                       # words to check in the whole record
    weak: tuple[Box, ...] = field(default_factory=tuple)  # ... on this page


def fold(text: str) -> str:
    """Letters as the search index compares them: no capitals, no accents."""
    plain = unicodedata.normalize("NFKD", text)
    return "".join(c for c in plain if not unicodedata.combining(c)).casefold()


def _box(word: OcrWord) -> Box:
    return (word.left, word.top, word.width, word.height)


def _refs(ref: str | None) -> tuple[int, int] | None:
    page, _, index = (ref or "").partition(":")
    return (int(page), int(index)) if page.isdigit() and index.isdigit() else None


class GlanceService:
    """Looks into records for the loupe."""

    def __init__(self, documents: DocumentService) -> None:
        self.documents = documents

    def glance(self, record_id: int, page: int = 0) -> Glance:
        """Page ``page`` (from 0) of a record, with its words still to check."""
        pages = self.documents.pages(record_id)
        if not pages:
            return Glance(None, 0)
        page = min(max(page, 0), len(pages) - 1)
        shown = pages[page]
        if self.documents.get_record(record_id).status not in HAS_TEXT_STATUSES:
            return Glance(shown, len(pages))
        version = self.documents.current_version(record_id)
        if version is None:
            return Glance(shown, len(pages))
        weak = [r for b in version.content.blocks for r in b.runs if r.weak]
        here = {ref[1] for r in weak if (ref := _refs(r.ref)) and ref[0] == page}
        ocr = self.documents.latest_ocr(shown.id) if here else None
        words = ocr.words if ocr else []
        boxes = tuple(_box(words[i]) for i in sorted(here) if i < len(words))
        return Glance(shown, len(pages), len(weak), boxes)

    def find(self, record_id: int, text: str) -> list[Place]:
        """Where the words of ``text`` stand in a record, in reading order. Words are
        compared as the search does (word beginnings, no accents); a word someone corrected
        is found by its corrected spelling, at its place on the scan."""
        wanted = tuple(fold(t) for t in _TOKEN.findall(text))
        if not wanted:
            return []
        version = self.documents.current_version(record_id)
        corrected: dict[tuple[int, int], str] = {}
        if version is not None:
            for block in version.content.blocks:
                for run in block.runs:
                    if (ref := _refs(run.ref)) is not None:
                        corrected[ref] = run.text
        places: list[Place] = []
        for n, page in enumerate(self.documents.pages(record_id)[:MAX_PAGES_SEARCHED]):
            ocr = self.documents.latest_ocr(page.id)
            for i, word in enumerate(ocr.words if ocr else []):
                spelled = fold(corrected.get((n, i), word.text))
                if any(token.startswith(wanted) for token in _TOKEN.findall(spelled)):
                    places.append(Place(n, _box(word)))
                    if len(places) >= MAX_PLACES:
                        return places
        return places
