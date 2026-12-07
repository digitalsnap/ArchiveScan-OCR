"""Runs the OCR pipeline for a record and stores the results (no Qt; used by JobManager).

Crash safety: a record is claimed by flipping ``imported``/``failed`` -> ``processing`` in one
UPDATE. Per-page outputs are written atomically; the final version and status change are one
transaction. If the app dies mid-job the record stays ``processing`` and
:meth:`ProcessingService.recover_interrupted` puts it back in the queue on the next start.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path

from app.data.db import Database
from app.data.models import Record, RecordStatus
from app.engine import imageio
from app.engine.document import Picture, document_from_layout
from app.engine.layout import PageLayout
from app.engine.ocr.base import EngineUnavailableError, OcrEngine, OcrError
from app.engine.pipeline import process_page, save_pictures
from app.fsutil import remove_stale_temp_files, sha256_file
from app.services.audit import AuditAction, write_audit
from app.services.common import Clock, iso, new_uuid, utcnow, write_outbox
from app.services.document_service import RECORDS_DIR, DocumentService
from app.services.errors import NotFoundError, OriginalChangedError
from app.services.settings_service import SettingsService

log = logging.getLogger(__name__)
Progress = Callable[[int, int], None]


class Cancelled(Exception):
    """The job was asked to stop between pages."""


def error_code(exc: BaseException) -> str:
    """Stable code stored in ``records.error`` and shown to staff in plain words."""
    if isinstance(exc, EngineUnavailableError):
        return "engine_missing"
    if isinstance(exc, OriginalChangedError):
        return "original_changed"
    if isinstance(exc, imageio.UnsupportedFileError):
        return "file_unreadable"
    if isinstance(exc, MemoryError):
        return "out_of_memory"
    if isinstance(exc, OSError):
        return "disk_error"
    if isinstance(exc, OcrError):
        return "ocr_failed"
    return "unexpected"


class ProcessingService:
    """Preprocess -> OCR -> layout -> save, for whole records."""

    def __init__(self, db: Database, documents: DocumentService, settings: SettingsService,
                 engine_factory: Callable[[], OcrEngine], clock: Clock = utcnow) -> None:
        self.db = db
        self.documents = documents
        self.settings = settings
        self._engine_factory = engine_factory
        self._engine: OcrEngine | None = None
        self._lock = threading.Lock()
        self.clock = clock

    @property
    def engine(self) -> OcrEngine:
        """The OCR engine, created on first use."""
        with self._lock:
            if self._engine is None:
                self._engine = self._engine_factory()
            return self._engine

    def pending_ids(self) -> list[int]:
        """Records waiting for OCR, first in first out (``queued_at``, then id)."""
        with self.db.read() as conn:
            rows = conn.execute("SELECT id FROM records WHERE status = 'imported'"
                                " AND deleted_at IS NULL ORDER BY queued_at, id")
            return [int(r[0]) for r in rows]

    def recover_interrupted(self) -> list[int]:
        """Re-queue records left in ``processing`` by a crash; clear half-written temp files.

        Records whose automatic correction was cut off go back to ``queued`` with their
        original ``queued_at``, so they keep their place in line.
        """
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            for row in conn.execute("SELECT uuid, ref_no FROM records WHERE ai_state = 'running'"
                                    " AND deleted_at IS NULL").fetchall():
                write_audit(conn, None, AuditAction.RECOVER, "record", row["uuid"],
                            {"ref_no": row["ref_no"], "stage": "correction"}, at=stamp)
            # an interrupted attempt does not count (as when the program closes normally)
            conn.execute("UPDATE records SET ai_state = 'queued',"
                         " ai_attempts = MAX(0, ai_attempts - 1) WHERE ai_state = 'running'")
            rows = conn.execute("SELECT id, uuid, ref_no, version FROM records"
                                " WHERE status = 'processing' AND deleted_at IS NULL").fetchall()
            for row in rows:
                conn.execute("UPDATE records SET status = 'imported', version = version + 1,"
                             " updated_at = ? WHERE id = ?", (stamp, row["id"]))
                write_audit(conn, None, AuditAction.RECOVER, "record", row["uuid"],
                            {"ref_no": row["ref_no"]}, at=stamp)
                write_outbox(conn, "record", row["uuid"], row["version"] + 1, "update",
                             {"status": "imported"}, stamp)
        removed = remove_stale_temp_files(self.documents.archive_root / RECORDS_DIR)
        if rows or removed:
            log.info("Recovered %d interrupted record(s); removed %d temp file(s)",
                     len(rows), removed)
        return [int(r["id"]) for r in rows]

    def claim(self, record_id: int) -> Record | None:
        """Atomically move a queued record to ``processing``; None if someone else has it."""
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE records SET status = 'processing', attempts = attempts + 1, error = NULL,"
                " version = version + 1, updated_at = ? WHERE id = ? AND deleted_at IS NULL"
                " AND status IN ('imported', 'failed')", (stamp, record_id))
            if cur.rowcount != 1:
                return None
            row = conn.execute("SELECT uuid, version FROM records WHERE id = ?",
                               (record_id,)).fetchone()
            write_outbox(conn, "record", row["uuid"], row["version"], "update",
                         {"status": "processing"}, stamp)
        return self.documents.get_record(record_id)

    def process_record(self, record_id: int, progress: Progress | None = None,
                       cancel: threading.Event | None = None) -> RecordStatus:
        """OCR every page of a record. Returns the record's resulting status."""
        record = self.claim(record_id)
        if record is None:
            try:
                return self.documents.get_record(record_id).status
            except NotFoundError:
                return RecordStatus.FAILED
        try:
            self._run(record, progress, cancel)
        except Cancelled:
            self._set_status(record, RecordStatus.IMPORTED, None, None)
            return RecordStatus.IMPORTED
        except Exception as exc:
            code = error_code(exc)
            log.exception("OCR failed for record %s (%s)", record.uuid, code)
            self._set_status(record, RecordStatus.FAILED, code, AuditAction.OCR_FAILED)
            return RecordStatus.FAILED
        return RecordStatus.NEEDS_REVIEW

    def _run(self, record: Record, progress: Progress | None,
             cancel: threading.Event | None) -> None:
        settings = self.settings.load()
        options = settings.pipeline_options(record.language)
        engine = self.engine
        missing = engine.check_languages(options.languages)
        if missing:
            raise EngineUnavailableError(f"missing languages: {missing}")
        pages = self.documents.pages(record.id)
        verified: set[str] = set()
        layouts: list[PageLayout] = []
        pictures: dict[tuple[int, int], Picture] = {}
        record_dir = self.documents.record_path(record)
        for n, page in enumerate(pages):
            if cancel is not None and cancel.is_set():
                raise Cancelled
            if progress:
                progress(n, len(pages))
            source = self.documents.abs_path(page.source_file)
            if page.source_file not in verified:
                if not source.is_file() or sha256_file(source) != page.source_sha256:
                    raise OriginalChangedError(page=page.page_no)
                verified.add(page.source_file)
            scan = imageio.load_page(source, page.source_page_index)
            result = process_page(scan, engine, options, page_index=n)
            display = imageio.save_display(result.display_image,
                                           record_dir / "processed" / f"page-{page.page_no:03d}",
                                           result.dpi or scan.dpi)
            pictures.update(save_pictures(result, record_dir, "processed", page.page_no))
            layouts.append(result.layout)
            self._store_page(page.id, display, result, scan.dpi, scan.low_dpi,
                             options.confidence_threshold)
        document = document_from_layout(layouts, options.confidence_threshold, pictures)
        self._store_document(record, document)
        if progress:
            progress(len(pages), len(pages))

    def _store_page(self, page_id: int, display: Path, result, dpi: int | None, low_dpi: bool,
                    threshold: float) -> None:
        stamp = iso(self.clock())
        rel = display.relative_to(self.documents.archive_root).as_posix()
        ocr = result.ocr
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO ocr_results (uuid, page_id, engine, languages, words_json, mean_conf,"
                " weak_words, rotation, skew, steps, seconds, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (new_uuid(), page_id, ocr.engine, ocr.languages,
                 json.dumps([w.to_dict() for w in ocr.words], ensure_ascii=False),
                 ocr.mean_confidence, ocr.weak_words(threshold), ocr.rotation, ocr.skew,
                 ",".join(result.steps), result.seconds, stamp))
            conn.execute("UPDATE pages SET display_path = ?, width = ?, height = ?, dpi = ?,"
                         " low_dpi = ?, version = version + 1, updated_at = ? WHERE id = ?",
                         (rel, ocr.width, ocr.height, dpi, int(low_dpi), stamp, page_id))

    def _store_document(self, record: Record, document) -> None:
        stamp = iso(self.clock())
        vid = new_uuid()
        # Queue rule 1: OCR never waits for correction. It only puts the record in the
        # correction line (same transaction) and returns.
        ai_state = "queued" if self.settings.load().auto_correct else "none"
        with self.db.transaction() as conn:
            current = conn.execute("SELECT MAX(version_no) FROM versions WHERE record_id = ?",
                                   (record.id,)).fetchone()[0] or 0
            conn.execute(
                "INSERT INTO versions (uuid, record_id, version_no, source, content_json,"
                " plain_text, created_at) VALUES (?, ?, ?, 'ocr', ?, ?, ?)",
                (vid, record.id, current + 1, document.to_json(), document.plain_text(), stamp))
            write_outbox(conn, "version", vid, 1, "insert",
                         {"record_uuid": record.uuid, "version_no": current + 1}, stamp)
            conn.execute("UPDATE records SET status = 'needs_review', error = NULL,"
                         " ai_state = ?, ai_note = NULL, ai_attempts = 0,"
                         " version = version + 1, updated_at = ? WHERE id = ?",
                         (ai_state, stamp, record.id))
            self.documents._reindex(conn, record.id)
            write_audit(conn, None, AuditAction.OCR_COMPLETE, "record", record.uuid,
                        {"ref_no": record.ref_no, "version_no": current + 1,
                         "weak_words": document.weak_count()}, at=stamp)
            write_outbox(conn, "record", record.uuid, record.version + 1, "update",
                         {"status": "needs_review"}, stamp)

    def _set_status(self, record: Record, status: RecordStatus, error: str | None,
                    action: str | None) -> None:
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            conn.execute("UPDATE records SET status = ?, error = ?, version = version + 1,"
                         " updated_at = ? WHERE id = ?", (str(status), error, stamp, record.id))
            if action:
                write_audit(conn, None, action, "record", record.uuid,
                            {"ref_no": record.ref_no, "error": error}, at=stamp)
            write_outbox(conn, "record", record.uuid, record.version + 1, "update",
                         {"status": str(status)}, stamp)
