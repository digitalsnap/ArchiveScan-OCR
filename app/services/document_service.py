"""Records: import (copy originals untouched), metadata, review workflow, versions and search."""

from __future__ import annotations

import contextlib
import datetime as dt
import os
import re
import shutil
import sqlite3
import stat
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from app.data.db import Database
from app.data.models import (
    EDITABLE_STATUSES,
    FINAL_STATUSES,
    OcrResultRow,
    Page,
    Record,
    RecordStatus,
    SearchHit,
    User,
    VersionRow,
    join_tags,
)
from app.engine import imageio
from app.engine.document import EditableDocument
from app.fsutil import atomic_path, safe_name, sha256_file
from app.services.audit import AuditAction, write_audit
from app.services.auth_service import Permission, require
from app.services.common import Clock, iso, new_uuid, queue_stamp, utcnow, write_outbox
from app.services.errors import (
    ConflictError,
    InvalidStateError,
    NotFoundError,
    OriginalChangedError,
    ValidationError,
)

RECORDS_DIR = "records"
AUTO_REF_PREFIX = "AS"
_TOKEN = re.compile(r"\w+", re.UNICODE)


@dataclass
class RecordMetadata:
    """Descriptive fields an encoder fills in at import (all optional except language)."""

    ref_no: str = ""
    title: str = ""
    doc_type: str = ""
    office: str = ""
    doc_date: str | None = None
    tags: list[str] = field(default_factory=list)
    language: str = "eng+fil"

    def normalised(self) -> RecordMetadata:
        """Trimmed copy; raises ValidationError for a bad date or language code."""
        doc_date = (self.doc_date or "").strip() or None
        if doc_date:
            try:
                dt.date.fromisoformat(doc_date)
            except ValueError as exc:
                raise ValidationError("date_invalid") from exc
        codes = [c for c in self.language.split("+") if c]
        if not codes or any(not c.isalpha() for c in codes):
            raise ValidationError("languages_invalid")
        if len(self.ref_no) > 100 or len(self.title) > 500:
            raise ValidationError("text_too_long")
        return RecordMetadata(ref_no=self.ref_no.strip(), title=self.title.strip(),
                              doc_type=self.doc_type.strip(), office=self.office.strip(),
                              doc_date=doc_date, tags=[t.strip() for t in self.tags if t.strip()],
                              language="+".join(codes))


def fts_query(text: str) -> str:
    """User words -> safe FTS5 query: every word must match, as a prefix."""
    tokens = _TOKEN.findall(text)
    return " ".join(f'"{t}"*' for t in tokens)


class NewWorkGate(Protocol):
    """Says whether new scans may be imported and read (the licence; see licence_service)."""

    def allows_new_work(self) -> bool:
        """True while new scans may be imported and read."""
        ...

    def check_new_work(self) -> None:
        """Raise a ServiceError when they may not."""
        ...


class DocumentService:
    """Owns records, pages, versions and the archive folder layout."""

    def __init__(self, db: Database, archive_root: Path, clock: Clock = utcnow,
                 licence: NewWorkGate | None = None) -> None:
        self.db = db
        self.archive_root = Path(archive_root)
        self.clock = clock
        self.licence = licence

    def check_new_work(self) -> None:
        """Raise LicenceError when the licence does not allow importing or reading now."""
        if self.licence is not None:
            self.licence.check_new_work()

    def may_read(self) -> bool:
        """True when records waiting in the queue may be read now."""
        return self.licence is None or self.licence.allows_new_work()

    # ----------------------------------------------------------------- paths
    def abs_path(self, relative: str) -> Path:
        """Absolute path of an archive-relative path."""
        return self.archive_root / relative

    def record_path(self, record: Record) -> Path:
        """Absolute folder of a record."""
        return self.abs_path(record.record_dir)

    def _allocate_dir(self, conn: sqlite3.Connection, year: int, ref_no: str) -> str:
        base = f"{RECORDS_DIR}/{year}/{safe_name(ref_no, fallback='record')}"
        candidate, n = base, 1
        while (self.abs_path(candidate).exists() or conn.execute(
                "SELECT 1 FROM records WHERE record_dir = ?", (candidate,)).fetchone()):
            n += 1
            candidate = f"{base}-{n}"
        return candidate

    def _next_ref_no(self, conn: sqlite3.Connection, year: int) -> str:
        prefix = f"{AUTO_REF_PREFIX}-{year}-"
        highest = 0
        for (ref,) in conn.execute("SELECT ref_no FROM records WHERE ref_no LIKE ?",
                                   (prefix + "%",)):
            tail = ref[len(prefix):]
            if tail.isdigit():
                highest = max(highest, int(tail))
        return f"{prefix}{highest + 1:05d}"

    # ----------------------------------------------------------------- import
    def inspect_files(self, paths: Iterable[Path]) -> list[imageio.ScanInfo]:
        """Page counts and DPI for the import screen. Raises ValidationError on bad files."""
        infos = []
        for path in paths:
            if not path.is_file():
                raise ValidationError("file_missing", name=path.name)
            if not imageio.is_supported(path):
                raise ValidationError("file_unsupported", name=path.name)
            try:
                infos.append(imageio.scan_info(path))
            except imageio.UnsupportedFileError as exc:
                raise ValidationError("scan_unreadable", name=path.name) from exc
        return infos

    def import_record(self, actor: User, files: list[Path], meta: RecordMetadata,
                      via: str = "") -> Record:
        """Create one record whose pages are all pages of ``files`` in order.

        Originals are copied into the archive (temp name, then rename), verified by
        SHA-256 and marked read-only. The source files are only ever read. ``via`` notes in
        the audit how the files came (``scanner_folder``); "" for a person's import.
        """
        require(actor, Permission.IMPORT)
        self.check_new_work()
        if not files:
            raise ValidationError("no_files")
        meta = meta.normalised()
        infos = self.inspect_files(files)
        now = self.clock()
        year = dt.date.fromisoformat(meta.doc_date).year if meta.doc_date else now.year

        with self.db.transaction() as conn:
            ref_no = meta.ref_no or self._next_ref_no(conn, now.year)
            if conn.execute("SELECT 1 FROM records WHERE ref_no = ? AND deleted_at IS NULL",
                            (ref_no,)).fetchone():
                raise ValidationError("ref_no_taken", ref_no=ref_no)
            record_dir = self._allocate_dir(conn, year, ref_no)
            self.abs_path(record_dir).mkdir(parents=True)  # reserve the folder

        try:
            copies = [self._copy_original(src, record_dir, n) for n, src in enumerate(files, 1)]
            return self._insert_record(actor, replace(meta, ref_no=ref_no), record_dir, files,
                                       infos, copies, now, via)
        except BaseException:
            self._discard_dir(self.abs_path(record_dir))
            raise

    def import_each(self, actor: User, files: list[Path], meta: RecordMetadata) -> list[Record]:
        """One record per file. A given reference number gets -1, -2, ... suffixes."""
        records = []
        for n, path in enumerate(files, 1):
            ref = f"{meta.ref_no.strip()}-{n}" if meta.ref_no.strip() and len(files) > 1 \
                else meta.ref_no
            records.append(self.import_record(
                actor, [path], replace(meta, ref_no=ref, title=meta.title or path.stem)))
        return records

    def _copy_original(self, src: Path, record_dir: str, n: int) -> tuple[str, str]:
        source_hash = sha256_file(src)
        name = f"{n:02d}-{safe_name(src.stem, fallback='scan')}{src.suffix.lower()}"
        dest = self.abs_path(record_dir) / "original" / name
        with atomic_path(dest) as tmp:
            shutil.copyfile(src, tmp)
            if sha256_file(tmp) != source_hash:
                raise OriginalChangedError(name=src.name)
        make_read_only(dest)
        return f"{record_dir}/original/{name}", source_hash

    @staticmethod
    def _discard_dir(path: Path) -> None:
        def make_writable(func, target, _exc) -> None:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            func(target)

        if path.exists():
            shutil.rmtree(path, onexc=make_writable)

    def _insert_record(self, actor: User, meta: RecordMetadata, record_dir: str,
                       files: list[Path], infos: list[imageio.ScanInfo],
                       copies: list[tuple[str, str]], now: dt.datetime,
                       via: str = "") -> Record:
        stamp = iso(now)
        rec_uuid = new_uuid()
        with self.db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO records (uuid, ref_no, title, doc_type, office, doc_date, tags,"
                " language, status, record_dir, created_by, created_at, updated_at, queued_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'imported', ?, ?, ?, ?, ?)",
                (rec_uuid, meta.ref_no, meta.title, meta.doc_type, meta.office, meta.doc_date,
                 join_tags(meta.tags), meta.language, record_dir, actor.id, stamp, stamp,
                 queue_stamp(now)))
            record_id = int(cur.lastrowid)
            page_no = 0
            low = 0
            for src, info, (rel, digest) in zip(files, infos, copies, strict=True):
                for index in range(info.pages):
                    page_no += 1
                    low += int(info.low_dpi)
                    conn.execute(
                        "INSERT INTO pages (uuid, record_id, page_no, source_file, source_name,"
                        " source_sha256, source_page_index, dpi, low_dpi, created_at, updated_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (new_uuid(), record_id, page_no, rel, src.name, digest, index,
                         info.dpi, int(info.low_dpi), stamp, stamp))
            self._reindex(conn, record_id)
            details = {"ref_no": meta.ref_no, "files": len(files), "pages": page_no,
                       "low_dpi_pages": low}
            if via:
                details["via"] = via
            write_audit(conn, actor, AuditAction.IMPORT, "record", rec_uuid, details, at=stamp)
            record = self._get(conn, record_id)
            write_outbox(conn, "record", rec_uuid, 1, "insert", record.to_payload(), stamp)
        return record

    # ----------------------------------------------------------------- queries
    def record_with_original(self, sha256: str) -> int | None:
        """The id of a record (deleted ones too) that has a file with this SHA-256 as an
        original, or None."""
        with self.db.read() as conn:
            row = conn.execute("SELECT record_id FROM pages WHERE source_sha256 = ? LIMIT 1",
                               (sha256,)).fetchone()
        return int(row[0]) if row else None

    _PAGE_COUNT = ("(SELECT COUNT(*) FROM pages p WHERE p.record_id = r.id"
                   " AND p.removed_at IS NULL) AS page_count")
    _SELECT = f"SELECT r.*, {_PAGE_COUNT} FROM records r"

    def _get(self, conn: sqlite3.Connection, record_id: int,
             include_deleted: bool = False) -> Record:
        row = conn.execute(f"{self._SELECT} WHERE r.id = ?", (record_id,)).fetchone()
        if row is None or (row["deleted_at"] and not include_deleted):
            raise NotFoundError(entity="record")
        return Record.from_row(row)

    def get_record(self, record_id: int, include_deleted: bool = False) -> Record:
        """One record with its page count."""
        with self.db.read() as conn:
            return self._get(conn, record_id, include_deleted)

    def list_records(self, statuses: Iterable[RecordStatus] | None = None,
                     limit: int = 2000) -> list[Record]:
        """Records (not deleted), most recently changed first."""
        sql = f"{self._SELECT} WHERE r.deleted_at IS NULL"
        args: list[object] = []
        wanted = [str(s) for s in statuses] if statuses else []
        if wanted:
            sql += f" AND r.status IN ({','.join('?' * len(wanted))})"
            args += wanted
        sql += " ORDER BY r.updated_at DESC, r.id DESC LIMIT ?"
        args.append(limit)
        with self.db.read() as conn:
            return [Record.from_row(r) for r in conn.execute(sql, args)]

    def status_counts(self) -> dict[RecordStatus, int]:
        """Number of records per status."""
        counts = dict.fromkeys(RecordStatus, 0)
        with self.db.read() as conn:
            for row in conn.execute("SELECT status, COUNT(*) AS n FROM records"
                                    " WHERE deleted_at IS NULL GROUP BY status"):
                counts[RecordStatus(row["status"])] = row["n"]
        return counts

    def known_values(self, column: str, limit: int = 200) -> list[str]:
        """Distinct document types or offices already used, for the entry suggestions."""
        if column not in ("doc_type", "office"):
            raise ValueError(column)
        with self.db.read() as conn:
            rows = conn.execute(f"SELECT DISTINCT {column} FROM records WHERE deleted_at IS NULL"
                                f" AND {column} != '' ORDER BY {column} COLLATE NOCASE LIMIT ?",
                                (limit,))
            return [r[0] for r in rows]

    def pages(self, record_id: int, include_removed: bool = False) -> list[Page]:
        """Pages of a record in order; pages a person took out only when asked for."""
        removed = "" if include_removed else " AND removed_at IS NULL"
        with self.db.read() as conn:
            rows = conn.execute(f"SELECT * FROM pages WHERE record_id = ?{removed}"
                                " ORDER BY page_no", (record_id,))
            return [Page.from_row(r) for r in rows]

    def latest_ocr(self, page_id: int) -> OcrResultRow | None:
        """Most recent OCR result of a page."""
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM ocr_results WHERE page_id = ?"
                               " ORDER BY id DESC LIMIT 1", (page_id,)).fetchone()
        return OcrResultRow.from_row(row) if row else None

    def current_version(self, record_id: int) -> VersionRow | None:
        """Latest saved text of a record."""
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM versions WHERE record_id = ?"
                               " ORDER BY version_no DESC LIMIT 1", (record_id,)).fetchone()
        return VersionRow.from_row(row) if row else None

    def version_history(self, record_id: int) -> list[tuple[int, str, str, str | None]]:
        """(version_no, source, created_at, username) newest first."""
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT v.version_no, v.source, v.created_at, u.username FROM versions v"
                " LEFT JOIN users u ON u.id = v.created_by WHERE v.record_id = ?"
                " ORDER BY v.version_no DESC", (record_id,))
            return [(r[0], r[1], r[2], r[3]) for r in rows]

    def verify_originals(self, record_id: int) -> list[tuple[Page, bool]]:
        """Re-hash every archived original and compare with the stored SHA-256."""
        results = []
        seen: dict[str, bool] = {}
        for page in self.pages(record_id, include_removed=True):
            if page.source_file not in seen:
                path = self.abs_path(page.source_file)
                seen[page.source_file] = path.is_file() and sha256_file(path) == page.source_sha256
            results.append((page, seen[page.source_file]))
        return results

    # ----------------------------------------------------------------- search
    def search(self, text: str, status: RecordStatus | None = None,
               limit: int = 200) -> list[SearchHit]:
        """Full-text search over reference number, title, metadata and text."""
        query = fts_query(text)
        if not query:
            return []
        sql = ("SELECT r.id, bm25(records_fts, 8.0, 4.0, 2.0, 1.0) AS rank"
               " FROM records_fts JOIN records r ON r.id = records_fts.rowid"
               " WHERE records_fts MATCH ? AND r.deleted_at IS NULL")
        args: list[object] = [query]
        if status:
            sql += " AND r.status = ?"
            args.append(str(status))
        sql += " ORDER BY rank LIMIT ?"
        args.append(limit)
        with self.db.read() as conn:
            try:
                ranks = {int(r["id"]): float(r["rank"]) for r in conn.execute(sql, args)}
                # the piece of text is costly: made for the hits shown, not for every one
                rows = conn.execute(
                    f"SELECT r.*, {self._PAGE_COUNT},"
                    " snippet(records_fts, 3, '[', ']', ' … ', 14) AS snip"
                    " FROM records_fts JOIN records r ON r.id = records_fts.rowid"
                    " WHERE records_fts MATCH ?"
                    f" AND +records_fts.rowid IN ({','.join('?' * len(ranks))})",
                    (query, *ranks)).fetchall()
            except sqlite3.OperationalError:
                return []
        found = {int(r["id"]): r for r in rows}
        return [SearchHit(Record.from_row(found[n]), found[n]["snip"] or "", rank)
                for n, rank in ranks.items() if n in found]

    def _reindex(self, conn: sqlite3.Connection, record_id: int) -> None:
        conn.execute("DELETE FROM records_fts WHERE rowid = ?", (record_id,))
        row = conn.execute("SELECT * FROM records WHERE id = ?", (record_id,)).fetchone()
        if row is None or row["deleted_at"]:
            return
        body = conn.execute("SELECT plain_text FROM versions WHERE record_id = ?"
                            " ORDER BY version_no DESC LIMIT 1", (record_id,)).fetchone()
        metadata = " ".join(str(row[k] or "") for k in
                            ("doc_type", "office", "doc_date", "tags", "language"))
        conn.execute("INSERT INTO records_fts (rowid, ref_no, title, metadata, body)"
                     " VALUES (?, ?, ?, ?, ?)",
                     (record_id, row["ref_no"], row["title"], metadata, body[0] if body else ""))

    # ----------------------------------------------------------------- changes
    def _bump(self, conn: sqlite3.Connection, record: Record, expected: Iterable[RecordStatus],
              sets: dict[str, object], actor: User | None, action: str,
              details: dict[str, object] | None = None) -> Record:
        """Update a record only if it is still in one of ``expected`` statuses."""
        stamp = iso(self.clock())
        allowed = [str(s) for s in expected]
        assignments = ", ".join(f"{k} = ?" for k in sets)
        cur = conn.execute(
            f"UPDATE records SET {assignments}{', ' if sets else ''}version = version + 1,"
            f" updated_at = ? WHERE id = ? AND deleted_at IS NULL"
            f" AND status IN ({','.join('?' * len(allowed))})",
            (*sets.values(), stamp, record.id, *allowed))
        if cur.rowcount != 1:
            raise InvalidStateError(status=str(record.status))
        self._reindex(conn, record.id)
        updated = self._get(conn, record.id, include_deleted=True)
        write_audit(conn, actor, action, "record", record.uuid,
                    {"ref_no": updated.ref_no, "status": str(updated.status), **(details or {})},
                    at=stamp)
        write_outbox(conn, "record", record.uuid, updated.version,
                     "delete" if updated.deleted_at else "update", updated.to_payload(), stamp)
        return updated

    @staticmethod
    def _take_over_from_ai(conn: sqlite3.Connection, record_id: int) -> None:
        """A person acted on the record first: automatic correction leaves it alone."""
        conn.execute("UPDATE records SET ai_state = 'skipped', ai_note = 'person'"
                     " WHERE id = ? AND ai_state = 'queued'", (record_id,))

    def update_metadata(self, actor: User, record_id: int, meta: RecordMetadata) -> Record:
        """Change descriptive fields. Approved/archived records need a reviewer."""
        require(actor, Permission.EDIT)
        meta = meta.normalised()
        if not meta.ref_no:
            raise ValidationError("ref_no_required")
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            if record.status in FINAL_STATUSES:
                require(actor, Permission.APPROVE)
            if record.status == RecordStatus.PROCESSING:
                raise InvalidStateError(status=str(record.status))
            if conn.execute("SELECT 1 FROM records WHERE ref_no = ? AND id != ?"
                            " AND deleted_at IS NULL", (meta.ref_no, record_id)).fetchone():
                raise ValidationError("ref_no_taken", ref_no=meta.ref_no)
            changed = [k for k, old, new in (
                ("ref_no", record.ref_no, meta.ref_no), ("title", record.title, meta.title),
                ("doc_type", record.doc_type, meta.doc_type),
                ("office", record.office, meta.office),
                ("doc_date", record.doc_date, meta.doc_date), ("tags", record.tags, meta.tags),
                ("language", record.language, meta.language)) if old != new]
            if not changed:
                return record
            return self._bump(conn, record, [record.status], {
                "ref_no": meta.ref_no, "title": meta.title, "doc_type": meta.doc_type,
                "office": meta.office, "doc_date": meta.doc_date, "tags": join_tags(meta.tags),
                "language": meta.language}, actor, AuditAction.METADATA, {"fields": changed})

    def save_draft(self, actor: User, record_id: int, document: EditableDocument,
                   base_version_no: int) -> VersionRow:
        """Save edited text as a new version. ``base_version_no`` guards against overwrites."""
        require(actor, Permission.EDIT)
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            if record.status not in EDITABLE_STATUSES:
                raise InvalidStateError(status=str(record.status))
            current = conn.execute("SELECT MAX(version_no) FROM versions WHERE record_id = ?",
                                   (record_id,)).fetchone()[0] or 0
            if current != base_version_no:
                raise ConflictError(current=current)
            self._take_over_from_ai(conn, record_id)
            vid = new_uuid()
            text = document.plain_text()
            conn.execute(
                "INSERT INTO versions (uuid, record_id, version_no, source, content_json,"
                " plain_text, created_by, created_at) VALUES (?, ?, ?, 'edit', ?, ?, ?, ?)",
                (vid, record_id, current + 1, document.to_json(), text, actor.id, stamp))
            write_outbox(conn, "version", vid, 1, "insert",
                         {"record_uuid": record.uuid, "version_no": current + 1}, stamp)
            self._bump(conn, record, EDITABLE_STATUSES, {}, actor, AuditAction.EDIT,
                       {"version_no": current + 1, "weak_remaining": document.weak_count()})
            row = conn.execute("SELECT * FROM versions WHERE uuid = ?", (vid,)).fetchone()
        return VersionRow.from_row(row)

    @staticmethod
    def _check_shown(conn: sqlite3.Connection, record_id: int, version_no: int | None) -> None:
        """Nobody passes on or approves a text they have not seen: ``version_no`` is the one
        on their screen (None: not asked)."""
        if version_no is None:
            return
        current = conn.execute("SELECT MAX(version_no) FROM versions WHERE record_id = ?",
                               (record_id,)).fetchone()[0] or 0
        if current != version_no:
            raise ConflictError("newer_text")

    def submit_for_review(self, actor: User, record_id: int,
                          version_no: int | None = None) -> Record:
        """Encoder hands the checked text to a reviewer."""
        require(actor, Permission.SUBMIT)
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            self._check_shown(conn, record_id, version_no)
            self._take_over_from_ai(conn, record_id)
            return self._bump(conn, record, EDITABLE_STATUSES,
                              {"status": str(RecordStatus.NEEDS_REVIEW),
                               "submitted_at": iso(self.clock()), "submitted_by": actor.id},
                              actor, AuditAction.SUBMIT)

    def approve(self, actor: User, record_id: int, version_no: int | None = None) -> Record:
        """Reviewer accepts the text; weak-word highlights are dropped from exports."""
        require(actor, Permission.APPROVE)
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            self._check_shown(conn, record_id, version_no)
            self._take_over_from_ai(conn, record_id)
            return self._bump(conn, record, [RecordStatus.NEEDS_REVIEW],
                              {"status": str(RecordStatus.APPROVED), "status_note": None,
                               "approved_at": iso(self.clock()), "approved_by": actor.id},
                              actor, AuditAction.APPROVE)

    def return_with_note(self, actor: User, record_id: int, note: str,
                         version_no: int | None = None) -> Record:
        """Reviewer sends the record back to the encoder with an explanation."""
        require(actor, Permission.APPROVE)
        if not note.strip():
            raise ValidationError("note_required")
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            self._check_shown(conn, record_id, version_no)
            self._take_over_from_ai(conn, record_id)
            return self._bump(conn, record, [RecordStatus.NEEDS_REVIEW],
                              {"status": str(RecordStatus.RETURNED), "status_note": note.strip(),
                               "submitted_at": None, "submitted_by": None},
                              actor, AuditAction.RETURN, {"note_chars": len(note.strip())})

    def reopen(self, actor: User, record_id: int) -> Record:
        """Put an approved or archived record back into review."""
        require(actor, Permission.REOPEN)
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            return self._bump(conn, record, FINAL_STATUSES,
                              {"status": str(RecordStatus.NEEDS_REVIEW), "approved_at": None,
                               "approved_by": None}, actor, AuditAction.REOPEN)

    def mark_archived(self, conn: sqlite3.Connection, actor: User, record: Record) -> Record:
        """Approved -> archived (called by the export service inside its transaction)."""
        return self._bump(conn, record, [RecordStatus.APPROVED],
                          {"status": str(RecordStatus.ARCHIVED)}, actor, AuditAction.ARCHIVE)

    def retry(self, actor: User, record_id: int) -> Record:
        """Queue a failed record for OCR again."""
        require(actor, Permission.IMPORT)
        self.check_new_work()
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            return self._bump(conn, record, [RecordStatus.FAILED],
                              {"status": str(RecordStatus.IMPORTED), "error": None,
                               "queued_at": queue_stamp(self.clock())},  # back of the line
                              actor, AuditAction.RETRY)

    def delete_record(self, actor: User, record_id: int) -> Record:
        """Hide a record (soft delete). Archived files are kept on disk."""
        require(actor, Permission.DELETE)
        with self.db.transaction() as conn:
            record = self._get(conn, record_id)
            self._take_over_from_ai(conn, record_id)
            allowed = [s for s in RecordStatus if s != RecordStatus.PROCESSING]
            return self._bump(conn, record, allowed, {"deleted_at": iso(self.clock())},
                              actor, AuditAction.DELETE)


def make_read_only(path: Path) -> None:
    """Mark a file read-only (best effort)."""
    with contextlib.suppress(OSError):
        os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
