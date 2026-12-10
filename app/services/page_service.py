"""Page tools: turn, move, take out, put back and split the pages of a record.

The original files are never changed: a page's turn and its half of a two-page spread are
stored and applied to a copy each time the page is read.

Moving pages and taking them out keeps the text: the record's current text is cut at its
page breaks, each page's part moves with its page, and the result is saved as a new
version. Pages that were turned, split, put back or asked to be read anyway are read
again, and only they: their text is left empty until the reading fills it in, the other
pages keep theirs (edits included). If the text no longer has one part per page (a page
break was deleted by hand), the whole record is read again instead.

Reading again replaces the text of those pages. When the record's text was changed after
it was read, that needs the person's say-so (``reread_ok``); the earlier text stays in the
record's history either way.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from app.data.db import Database
from app.data.models import FINAL_STATUSES, Page, Record, RecordStatus, User, VersionRow
from app.engine import pageops
from app.services.audit import AuditAction
from app.services.auth_service import Permission, require
from app.services.common import Clock, iso, new_uuid, queue_stamp, utcnow, write_outbox
from app.services.document_service import DocumentService
from app.services.errors import (
    ConflictError,
    InvalidStateError,
    ServiceError,
    ValidationError,
)

ALLOWED = (RecordStatus.IMPORTED, RecordStatus.FAILED, RecordStatus.NEEDS_REVIEW,
           RecordStatus.RETURNED)


@dataclass(frozen=True)
class PageEdit:
    """One page as a person wants it, in the order wanted.

    ``uuid`` is the page's; a right half made by splitting has ``uuid`` "" and names the
    page it was cut from in ``split_of`` (that page becomes the left half). A right half
    left out of the list is joined back to its left half.
    """

    uuid: str
    rotation: int | None = None  # clockwise degrees; None: turned upright automatically
    part: str = ""
    removed: bool = False
    read_anyway: bool = False
    split_of: str = ""


def _has_text(blocks) -> bool:
    return any(b.text.strip() or b.pictures or b.rows for b in blocks)


def _payload(conn: sqlite3.Connection, page_id: int, record_uuid: str) -> tuple[str, int, dict]:
    row = conn.execute("SELECT * FROM pages WHERE id = ?", (page_id,)).fetchone()
    return row["uuid"], row["version"], {
        "record_uuid": record_uuid, "page_no": row["page_no"],
        "user_rotation": row["user_rotation"], "part": row["part"],
        "read_anyway": row["read_anyway"], "removed_at": row["removed_at"],
        "needs_read": row["needs_read"]}


class PageService:
    """Changes to the pages of a record (``Permission.EDIT``)."""

    def __init__(self, db: Database, documents: DocumentService, clock: Clock = utcnow) -> None:
        self.db = db
        self.documents = documents
        self.clock = clock

    def apply(self, actor: User, record_id: int, edits: list[PageEdit], *,
              base_version_no: int | None = None, reread_ok: bool = False) -> Record:
        """Put the record's pages as ``edits`` say. Returns the record; its status is
        ``imported`` when pages are to be read again (queue it)."""
        require(actor, Permission.EDIT)
        try:  # asked before the transaction: the licence check may write its dates
            self.documents.check_new_work()
            blocked: ServiceError | None = None
        except ServiceError as exc:
            blocked = exc
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            record = self.documents._get(conn, record_id)
            if record.status in FINAL_STATUSES or record.status not in ALLOWED:
                raise InvalidStateError(status=str(record.status))
            stored = [Page.from_row(r) for r in conn.execute(
                "SELECT * FROM pages WHERE record_id = ? ORDER BY page_no", (record_id,))]
            joined = self._check(stored, edits)
            row = conn.execute("SELECT * FROM versions WHERE record_id = ?"
                               " ORDER BY version_no DESC LIMIT 1", (record_id,)).fetchone()
            current = VersionRow.from_row(row) if row else None
            if (base_version_no is not None and current is not None
                    and current.version_no != base_version_no):
                raise ConflictError(current=current.version_no)

            by_uuid = {p.uuid: p for p in stored}
            active = [e for e in edits if not e.removed]
            read: dict[int, bool] = {}  # position in ``active`` -> read again
            for n, edit in enumerate(active):
                page = by_uuid.get(edit.uuid)
                read[n] = page is None or page.needs_read or (
                    edit.rotation != page.user_rotation or edit.part != page.part
                    or page.removed_at is not None or (edit.read_anyway and not page.read_anyway))

            read_with = {row[0]: row[1] for row in conn.execute(  # the automatic turn
                "SELECT page_id, rotation FROM ocr_results WHERE page_id IN "
                f"({','.join('?' * len(stored))})", [p.id for p in stored])} if stored else {}
            counts = self._counts(stored, edits, joined, read_with)
            version_no = None
            if current is not None:
                old = self._old_texts(stored, current)
                document, read, whole = self._text(stored, active, read, current, old)
                if whole:  # everything is read again
                    lost = _has_text(current.content.blocks)
                else:
                    lost = any(read[n] and _has_text(old.get(edit.uuid, []))
                               for n, edit in enumerate(active))
                # text read just now is not lost: it is read the same way again
                if lost and current.source != "ocr" and not reread_ok:
                    raise ValidationError("pages_reread_edits")
                if document.to_json() != current.content.to_json():
                    version_no = current.version_no + 1
                    vid = new_uuid()
                    conn.execute(
                        "INSERT INTO versions (uuid, record_id, version_no, source,"
                        " content_json, plain_text, created_by, created_at)"
                        " VALUES (?, ?, ?, 'edit', ?, ?, ?, ?)",
                        (vid, record_id, version_no, document.to_json(),
                         document.plain_text(), actor.id, stamp))
                    write_outbox(conn, "version", vid, 1, "insert",
                                 {"record_uuid": record.uuid, "version_no": version_no}, stamp)
                if whole:
                    counts["read_again"] = len(active)

            counts["redactions_removed"] = self._write_pages(
                conn, record, stored, edits, joined, read, stamp)
            reading = current is not None and any(read.values())
            if current is not None:
                counts.setdefault("read_again", sum(read.values()))
            sets: dict[str, object] = {}
            if reading:
                if blocked is not None:  # nothing is changed when it may not be read
                    raise blocked
                sets = {"status": str(RecordStatus.IMPORTED), "error": None,
                        "queued_at": queue_stamp(self.clock())}
                # a person is at work on this record: no automatic correction and sending
                self.documents._take_over_from_ai(conn, record_id)
            details = {k: v for k, v in counts.items() if v}
            if version_no:
                details["version_no"] = version_no
            return self.documents._bump(conn, record, ALLOWED, sets, actor, AuditAction.PAGES,
                                        details)

    # ----------------------------------------------------------------- checks
    @staticmethod
    def _check(stored: list[Page], edits: list[PageEdit]) -> list[Page]:
        """Raise ValidationError unless ``edits`` fit the stored pages; the right halves
        joined back (left out of ``edits``)."""
        by_uuid = {p.uuid: p for p in stored}
        named = [e.uuid for e in edits if e.uuid]
        if len(named) != len(set(named)) or any(u not in by_uuid for u in named):
            raise ValidationError("pages_changed")
        for edit in edits:
            if edit.rotation not in (None, *pageops.ROTATIONS) or edit.part not in pageops.PARTS:
                raise ValidationError("pages_changed")
            if not edit.uuid:
                left = next((e for e in edits if e.uuid == edit.split_of), None)
                if left is None or left.part != "left" or edit.part != "right":
                    raise ValidationError("pages_changed")
        joined = []
        for page in stored:
            if page.uuid in named:
                continue
            partner = next((e for e in edits if e.uuid and by_uuid[e.uuid].part == "left"
                            and by_uuid[e.uuid].source_file == page.source_file
                            and by_uuid[e.uuid].source_page_index == page.source_page_index
                            and e.part == ""), None)
            if page.part != "right" or partner is None:
                raise ValidationError("pages_changed")
            joined.append(page)
        if not any(not e.removed for e in edits):
            raise ValidationError("pages_keep_one")
        return joined

    @staticmethod
    def _counts(stored: list[Page], edits: list[PageEdit], joined: list[Page],
                read_with: dict[int, int] | None = None) -> dict[str, int]:
        """What changed, for the audit. A page set to the turn it was read with (as a split
        does: its halves keep that turn) is not counted as turned."""
        read_with = read_with or {}

        def turned(page: Page, edit: PageEdit) -> bool:
            before = page.user_rotation
            if before is None:
                before = read_with.get(page.id, 0) % 360
            if edit.rotation is None:  # back to automatic
                return page.user_rotation is not None
            return edit.rotation % 360 != before

        by_uuid = {p.uuid: p for p in stored}
        before = [p.uuid for p in stored if p.removed_at is None]
        after = [e.uuid for e in edits if not e.removed and e.uuid]
        kept = [u for u in after if u in before]
        order = [u for u in before if u in kept]
        old = [by_uuid[e.uuid] for e in edits if e.uuid]
        pairs = list(zip(old, [e for e in edits if e.uuid], strict=True))
        return {
            "moved": sum(1 for a, b in zip(order, kept, strict=True) if a != b),
            "removed": sum(1 for p, e in pairs if e.removed and p.removed_at is None),
            "restored": sum(1 for p, e in pairs if not e.removed and p.removed_at is not None),
            "turned": sum(1 for p, e in pairs if turned(p, e) and not e.removed),
            "split": sum(1 for e in edits if not e.uuid),
            "joined": len(joined),
            "read_anyway": sum(1 for p, e in pairs if e.read_anyway and not p.read_anyway),
        }

    # ----------------------------------------------------------------- the text
    @staticmethod
    def _old_texts(stored: list[Page], current: VersionRow) -> dict[str, list]:
        """Each page's part of the current text, by page uuid ({}: the parts and the pages
        no longer match)."""
        before = [p.uuid for p in stored if p.removed_at is None]
        texts = pageops.page_texts(current.content)
        return dict(zip(before, texts, strict=True)) if len(texts) == len(before) else {}

    @staticmethod
    def _text(stored: list[Page], active: list[PageEdit], read: dict[int, bool],
              current: VersionRow, old: dict[str, list]):
        """The text with each page's part where the page now is: (document, read, whole)."""
        whole = not old
        before = [p.uuid for p in stored if p.removed_at is None]
        setups = dict(zip(before, pageops.setups_of(current.content, len(before)), strict=True))
        read = dict(read)
        pages, page_setups = [], []
        for n, edit in enumerate(active):
            if whole or read[n] or edit.uuid not in old:
                read[n] = True  # left empty until it is read
                pages.append([])
                page_setups.append(None)
            else:
                pages.append(pageops.renumber(old[edit.uuid], n))
                page_setups.append(setups[edit.uuid])
        return pageops.join_pages(pages, page_setups), read, whole

    # ----------------------------------------------------------------- the pages
    def _write_pages(self, conn: sqlite3.Connection, record: Record, stored: list[Page],
                     edits: list[PageEdit], joined: list[Page], read: dict[int, bool],
                     stamp: str) -> int:
        """Store the pages' order and settings; returns redaction marks taken off pages
        that were turned or split (their boxes no longer fit)."""
        by_uuid = {p.uuid: p for p in stored}
        unmarked = 0
        for page in joined:  # a right half joined back to its left half
            unmarked += self._drop_marks(conn, page.id, stamp, delete=True)
            conn.execute("DELETE FROM ocr_results WHERE page_id = ?", (page.id,))
            conn.execute("DELETE FROM pages WHERE id = ?", (page.id,))
            write_outbox(conn, "page", page.uuid, page.version + 1, "delete",
                         {"record_uuid": record.uuid}, stamp)
        # out of the way of UNIQUE (record_id, page_no) while the pages are renumbered
        conn.execute("UPDATE pages SET page_no = -page_no WHERE record_id = ?", (record.id,))
        ordered = [e for e in edits if not e.removed] + [e for e in edits if e.removed]
        active_n = {id(e): n for n, e in enumerate(e for e in edits if not e.removed)}
        for page_no, edit in enumerate(ordered, 1):
            needs = read.get(active_n.get(id(edit), -1), False) if not edit.removed else False
            if not edit.uuid:  # the right half of a spread just split
                left = by_uuid[edit.split_of]
                cur = conn.execute(
                    "INSERT INTO pages (uuid, record_id, page_no, source_file, source_name,"
                    " source_sha256, source_page_index, dpi, low_dpi, user_rotation, part,"
                    " needs_read, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'right', 1, ?, ?)",
                    (new_uuid(), record.id, page_no, left.source_file, left.source_name,
                     left.source_sha256, left.source_page_index, left.dpi, int(left.low_dpi),
                     edit.rotation, stamp, stamp))
                uuid, version, payload = _payload(conn, int(cur.lastrowid), record.uuid)
                write_outbox(conn, "page", uuid, version, "insert", payload, stamp)
                continue
            page = by_uuid[edit.uuid]
            removed_at = (page.removed_at or stamp) if edit.removed else None
            if edit.rotation != page.user_rotation or edit.part != page.part:
                unmarked += self._drop_marks(conn, page.id, stamp)
            changed = (page_no != page.page_no or edit.rotation != page.user_rotation
                       or edit.part != page.part or edit.read_anyway != page.read_anyway
                       or removed_at != page.removed_at or needs != page.needs_read)
            if not changed:
                conn.execute("UPDATE pages SET page_no = ? WHERE id = ?", (page_no, page.id))
                continue
            conn.execute(
                "UPDATE pages SET page_no = ?, user_rotation = ?, part = ?, read_anyway = ?,"
                " removed_at = ?, needs_read = ?, version = version + 1, updated_at = ?"
                " WHERE id = ?",
                (page_no, edit.rotation, edit.part, int(edit.read_anyway), removed_at,
                 int(needs), stamp, page.id))
            if changed:
                uuid, version, payload = _payload(conn, page.id, record.uuid)
                write_outbox(conn, "page", uuid, version, "update", payload, stamp)
        return unmarked

    @staticmethod
    def _drop_marks(conn: sqlite3.Connection, page_id: int, stamp: str,
                    delete: bool = False) -> int:
        """Take the redaction marks off a page (``delete``: the page itself goes); returns
        how many were in use."""
        rows = conn.execute("SELECT uuid, version, removed_at FROM redactions"
                            " WHERE page_id = ?", (page_id,)).fetchall()
        used = 0
        for row in rows:
            used += row["removed_at"] is None
            if delete:
                conn.execute("DELETE FROM redactions WHERE uuid = ?", (row["uuid"],))
                write_outbox(conn, "redaction", row["uuid"], row["version"] + 1, "delete",
                             {}, stamp)
            elif row["removed_at"] is None:
                conn.execute("UPDATE redactions SET removed_at = ?, version = version + 1,"
                             " updated_at = ? WHERE uuid = ?", (stamp, stamp, row["uuid"]))
                write_outbox(conn, "redaction", row["uuid"], row["version"] + 1, "update",
                             {"removed_at": stamp}, stamp)
        return used
