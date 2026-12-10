"""Black-box marks for redacted copies (FOI requests, Data Privacy Act).

A mark is a box on a page picture shown in review, made by hand or ticked from what was
found (ID and contact numbers, birth dates, names from the office's list). Only where the
box is and why it was made are stored, never the text under it. Marks on a page that is
turned or split are taken off (the boxes no longer fit).

Each mark also keeps the fingerprint of the page picture it was drawn on. A page read again
can come out cropped or straightened a little differently; its boxes would then miss what
they covered. Such marks are "to check again": no redacted copy is made until a person has
looked at them on the new picture (:meth:`RedactionService.save` with ``checked``).
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from app.data.db import Database
from app.data.models import HAS_TEXT_STATUSES, Page, User
from app.engine import redact
from app.engine.ocr.base import OcrWord
from app.fsutil import sha256_file
from app.services.audit import AuditAction, write_audit
from app.services.auth_service import Permission, require
from app.services.common import Clock, iso, new_uuid, utcnow, write_outbox
from app.services.document_service import DocumentService
from app.services.errors import InvalidStateError, ValidationError
from app.services.settings_service import SettingsService

Box = tuple[int, int, int, int]
SOURCES = ("hand", "found", "list")


@dataclass(frozen=True)
class Mark:
    """A black box on a page picture."""

    page_id: int
    box: Box
    source: str = "hand"  # hand / found / list
    label: str = "hand"   # what was found (redact.LABELS)
    uuid: str = ""        # "" for a mark not yet saved
    picture: str = ""     # SHA-256 of the page picture it was drawn on ("" not known)


@dataclass(frozen=True)
class Proposal:
    """Something found that may be blacked out (its text is for showing only)."""

    mark: Mark
    page_no: int  # 1-based place among the record's pages
    text: str


def load_marks(db: Database, record_id: int) -> list[Mark]:
    """The record's marks in use, page by page."""
    with db.read() as conn:
        rows = conn.execute("SELECT * FROM redactions WHERE record_id = ? AND removed_at IS NULL"
                            " ORDER BY page_id, top, left", (record_id,)).fetchall()
    return [Mark(r["page_id"], (r["left"], r["top"], r["width"], r["height"]), r["source"],
                 r["label"], r["uuid"], r["picture_sha256"] or "") for r in rows]


def picture_sha256(documents: DocumentService, page: Page) -> str:
    """The fingerprint of the page picture shown in review ("" when there is none)."""
    if not page.display_path:
        return ""
    path = documents.abs_path(page.display_path)
    return sha256_file(path) if path.is_file() else ""


def stale_pages(documents: DocumentService, record_id: int, marks: list[Mark]) -> list[int]:
    """Ids of the pages (in page order) whose marks were drawn on another picture than the
    one the page has now, or on one not known: their boxes must be checked again."""
    out = []
    for page in documents.pages(record_id):
        on_page = [m for m in marks if m.page_id == page.id]
        if on_page:
            shown = picture_sha256(documents, page)
            if any(not m.picture or m.picture != shown for m in on_page):
                out.append(page.id)
    return out


class RedactionService:
    """Find, keep and change the marks of a record."""

    def __init__(self, db: Database, documents: DocumentService, settings: SettingsService,
                 clock: Clock = utcnow) -> None:
        self.db = db
        self.documents = documents
        self.settings = settings
        self.clock = clock

    def marks(self, record_id: int) -> list[Mark]:
        """The record's marks in use."""
        return load_marks(self.db, record_id)

    def stale_pages(self, record_id: int) -> list[int]:
        """Ids of the pages read again since they were marked (see :func:`stale_pages`)."""
        return stale_pages(self.documents, record_id, self.marks(record_id))

    def page_words(self, record_id: int) -> tuple[list[Page], dict[int, list[OcrWord]]]:
        """The record's pages and the words read on each (by place)."""
        pages = self.documents.pages(record_id)
        words = {}
        for n, page in enumerate(pages):
            ocr = self.documents.latest_ocr(page.id)
            words[n] = ocr.words if ocr else []
        return pages, words

    def propose(self, record_id: int) -> list[Proposal]:
        """What may be blacked out, found in the record's current text."""
        version = self.documents.current_version(record_id)
        if version is None:
            return []
        pages, words = self.page_words(record_id)
        terms = self.settings.load().redact_terms
        out = []
        for found in redact.find(version.content, words, terms):
            page = pages[found.page]
            source = "list" if found.label == "list" else "found"
            box = redact.box_of(words[found.page], found.words)
            out.append(Proposal(Mark(page.id, box, source, found.label), found.page + 1,
                                found.text))
        return out

    def save(self, actor: User, record_id: int, marks: list[Mark],
             checked: Iterable[int] = ()) -> list[Mark]:
        """Keep exactly ``marks`` (saved ones by uuid, new ones without); returns them.

        New marks are tied to the page picture shown now. ``checked``: ids of pages whose
        boxes a person has just looked at on the page's picture now; their saved marks are
        tied to it too (they are no longer "to check again").
        """
        require(actor, Permission.EXPORT)
        stamp = iso(self.clock())
        checked = set(checked)
        wanted = checked | {m.page_id for m in marks if not m.uuid}
        shown = {p.id: picture_sha256(self.documents, p)  # hashed outside the transaction
                 for p in self.documents.pages(record_id) if p.id in wanted}
        with self.db.transaction() as conn:
            record = self.documents._get(conn, record_id)
            if record.status not in HAS_TEXT_STATUSES:
                raise InvalidStateError(status=str(record.status))
            page_ids = {int(r[0]) for r in conn.execute(
                "SELECT id FROM pages WHERE record_id = ? AND removed_at IS NULL",
                (record_id,))}
            current = {r["uuid"]: r for r in conn.execute(
                "SELECT * FROM redactions WHERE record_id = ? AND removed_at IS NULL",
                (record_id,))}
            for mark in marks:
                if (mark.page_id not in page_ids or mark.source not in SOURCES
                        or mark.box[2] <= 0 or mark.box[3] <= 0
                        or (mark.uuid and mark.uuid not in current)):
                    raise ValidationError("redaction_changed")
            keep = {m.uuid for m in marks if m.uuid}
            removed = 0
            for uuid, row in current.items():
                if uuid not in keep:
                    removed += 1
                    conn.execute("UPDATE redactions SET removed_at = ?, version = version + 1,"
                                 " updated_at = ? WHERE uuid = ?", (stamp, stamp, uuid))
                    write_outbox(conn, "redaction", uuid, row["version"] + 1, "update",
                                 {"removed_at": stamp}, stamp)
            rechecked = 0
            for uuid, row in current.items():
                picture = shown.get(row["page_id"])
                if (uuid in keep and row["page_id"] in checked and picture
                        and row["picture_sha256"] != picture):
                    rechecked += 1
                    conn.execute("UPDATE redactions SET picture_sha256 = ?,"
                                 " version = version + 1, updated_at = ? WHERE uuid = ?",
                                 (picture, stamp, uuid))
                    write_outbox(conn, "redaction", uuid, row["version"] + 1, "update",
                                 {"picture_sha256": picture}, stamp)
            added = [m for m in marks if not m.uuid]
            for mark in added:
                self._insert(conn, record_id, record.uuid, actor, mark,
                             shown.get(mark.page_id, ""), stamp)
            if added or removed or rechecked:
                kinds = Counter(m.source for m in marks)
                details = {"ref_no": record.ref_no, "added": len(added), "removed": removed,
                           "marks": len(marks), **{s: kinds[s] for s in SOURCES if kinds[s]}}
                if rechecked:
                    details["checked_again"] = rechecked
                write_audit(conn, actor, AuditAction.REDACT, "record", record.uuid, details,
                            at=stamp)
        return self.marks(record_id)

    @staticmethod
    def _insert(conn: sqlite3.Connection, record_id: int, record_uuid: str, actor: User,
                mark: Mark, picture: str, stamp: str) -> None:
        uuid = new_uuid()
        left, top, width, height = (int(v) for v in mark.box)
        label = mark.label if mark.label in redact.LABELS else mark.source
        conn.execute(
            "INSERT INTO redactions (uuid, record_id, page_id, left, top, width, height,"
            " source, label, picture_sha256, created_by, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (uuid, record_id, mark.page_id, max(0, left), max(0, top), width, height,
             mark.source, label, picture or None, actor.id, stamp, stamp))
        page_uuid = conn.execute("SELECT uuid FROM pages WHERE id = ?",
                                 (mark.page_id,)).fetchone()[0]
        write_outbox(conn, "redaction", uuid, 1, "insert",
                     {"record_uuid": record_uuid, "page_uuid": page_uuid,
                      "box": [left, top, width, height], "source": mark.source,
                      "label": label, "picture_sha256": picture or None}, stamp)
