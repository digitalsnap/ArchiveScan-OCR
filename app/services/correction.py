"""Automatic correction stage: after OCR, before approval (no Qt; driven by JobManager).

Queue rules (each one is tested in tests/unit/test_correction.py):

1. Stages never wait on each other. OCR ends by putting the record in this line
   (``ai_state = 'queued'``) and returns; this stage never calls OCR.
2. One owner per resource. Only the correction thread talks to the language model.
3. No lock is held during long work. Claiming and storing are short transactions; the
   correction itself runs outside them.
4. Every question has a time limit; a stuck model is ended and the record moves on.
5. Bounded retries: a record that fails twice is sent for approval as read.
6. After a crash, records cut off mid-correction go back in line at their old place.

Records are taken strictly first in, first out (``queued_at``, then id).
"""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from app import config, sysinfo
from app.data.db import Database
from app.data.models import AiState, Record
from app.engine.correct.base import Chooser, Question
from app.engine.correct.corrector import Cancelled, CorrectionReport, Corrector
from app.engine.correct.lexicon import Lexicon, word_core
from app.engine.correct.model_helper import ModelHelper
from app.services.audit import AuditAction, write_audit
from app.services.common import Clock, iso, new_uuid, queue_stamp, utcnow, write_outbox
from app.services.document_service import DocumentService
from app.services.settings_service import SettingsService

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 2
LEXICON_LANGUAGES = ("eng", "fil", "ceb")
ARCHIVE_WORD_RECORDS = 3000   # most recent approved records whose words are trusted
GIVE_UP_AFTER_FAILURES = 3    # model start/answer failures in a row before it is switched off
LEXICON_IDLE_S = 600.0         # without corrections before the word lists are put away
_SPLIT = re.compile(r"\s+")


class CorrectionService:
    """Claims queued records, corrects them and sends them for approval."""

    def __init__(self, db: Database, documents: DocumentService,
                 lexicon_factory: Callable[[], Lexicon] | None = None,
                 clock: Clock = utcnow, settings: SettingsService | None = None) -> None:
        self.db = db
        self.documents = documents
        self.clock = clock
        self.settings = settings
        self._local: tuple[tuple[int, str], Lexicon] | None = None
        self._lexicon_factory = lexicon_factory or default_lexicon
        self._lexicon: Lexicon | None = None
        self._lexicon_used = 0.0
        self._archive: tuple[tuple[int, str | None], Lexicon] | None = None
        self._lock = threading.Lock()

    # ----------------------------------------------------------------- word lists
    def lexicon(self) -> Lexicon:
        """General word lists, read when first needed."""
        with self._lock:
            self._lexicon_used = time.monotonic()
            if self._lexicon is None:
                self._lexicon = self._lexicon_factory()
                log.info("Word lists loaded: %d words", len(self._lexicon))
            return self._lexicon

    def forget_if_idle(self) -> None:
        """Give the memory of the word lists back (about 90 MB) once nothing has been
        corrected for a while; they are read again, in a second or two, when needed."""
        with self._lock:
            if self._lexicon is not None \
                    and time.monotonic() - self._lexicon_used > LEXICON_IDLE_S:
                self._lexicon = None
                log.info("Word lists put away")

    def archive_words(self) -> Lexicon:
        """Words from approved records (people checked them), refreshed when that changes."""
        with self.db.read() as conn:
            key_row = conn.execute(
                "SELECT COUNT(*), MAX(approved_at) FROM records WHERE deleted_at IS NULL"
                " AND status IN ('approved', 'archived')").fetchone()
            key = (int(key_row[0]), key_row[1])
            if self._archive is not None and self._archive[0] == key:
                return self._archive[1]
            words = Lexicon()
            rows: list[sqlite3.Row] = []
            if self._archive is not None and key[0] > self._archive[0][0]:
                (count, last), known = self._archive
                rows = self._approved_texts(conn, last or "")
                if len(rows) == key[0] - count:  # only approvals since: add their words
                    words.include(known)
                else:
                    rows = []
            if not rows:
                rows = self._approved_texts(conn)
        for row in rows:
            words.add(core for token in _SPLIT.split(row[0]) if (core := word_core(token)))
        self._archive = (key, words)
        return words

    @staticmethod
    def _approved_texts(conn: sqlite3.Connection, after: str = "") -> list[sqlite3.Row]:
        """Texts of the newest approved records, or only of those approved after ``after``."""
        return conn.execute(
            "SELECT v.plain_text FROM records r JOIN versions v ON v.record_id = r.id"
            " WHERE r.deleted_at IS NULL AND r.status IN ('approved', 'archived')"
            " AND (? = '' OR r.approved_at > ?)"
            " AND v.version_no = (SELECT MAX(version_no) FROM versions"
            "                     WHERE record_id = r.id)"
            " ORDER BY r.approved_at DESC LIMIT ?", (after, after, ARCHIVE_WORD_RECORDS)).fetchall()

    def local_words(self) -> Lexicon:
        """Words of this office: from approved records and the office word list
        (Settings). Entries of more than one word count word by word."""
        archive = self.archive_words()
        office = self.settings.load().office_words if self.settings is not None else []
        if not office:
            return archive
        key = (id(archive), hashlib.sha256("\n".join(office).encode("utf-8")).hexdigest())
        if self._local is not None and self._local[0] == key:
            return self._local[1]
        words = Lexicon(core for entry in office for token in _SPLIT.split(entry)
                        if (core := word_core(token)))
        words.include(archive)
        self._local = (key, words)
        return words

    # ----------------------------------------------------------------- queue
    def queued_count(self) -> int:
        """Records waiting for correction."""
        with self.db.read() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM records WHERE ai_state = 'queued'"
                                    " AND deleted_at IS NULL").fetchone()[0])

    def claim_next(self) -> Record | None:
        """Take the record that has waited longest (one short transaction)."""
        with self.db.transaction() as conn:
            row = conn.execute(
                "UPDATE records SET ai_state = 'running', ai_attempts = ai_attempts + 1"
                " WHERE id = (SELECT id FROM records WHERE ai_state = 'queued'"
                "             AND deleted_at IS NULL ORDER BY queued_at, id LIMIT 1)"
                " AND ai_state = 'queued' RETURNING id").fetchone()
        return self.documents.get_record(int(row[0])) if row else None

    def run(self, record: Record, chooser: Chooser | None = None, note: str | None = None,
            cancel: threading.Event | None = None) -> AiState:
        """Correct a claimed record and store the result. Never raises (except nothing)."""
        try:
            version = self.documents.current_version(record.id)
            if version is None:
                return self.attempt_failed(record, "no_text")
            if version.source != "ocr":  # a person saved it before its turn came
                return self._skip(record.id)
            report = Corrector(self.lexicon()).correct(
                version.content, chooser, extra=self.local_words(), note=note, cancel=cancel)
            return self._store(record, version.version_no, version.content, report)
        except Cancelled:
            self.release(record.id)
            return AiState.QUEUED
        except Exception:
            log.exception("Automatic correction failed for record %s", record.uuid)
            return self.attempt_failed(record, "unexpected")

    def _skip(self, record_id: int) -> AiState:
        with self.db.transaction() as conn:
            conn.execute("UPDATE records SET ai_state = 'skipped', ai_note = 'person'"
                         " WHERE id = ? AND ai_state = 'running'", (record_id,))
        return AiState.SKIPPED

    def release(self, record_id: int) -> None:
        """Put a record back at its old place in line (the program is closing)."""
        with self.db.transaction() as conn:
            conn.execute("UPDATE records SET ai_state = 'queued',"
                         " ai_attempts = MAX(0, ai_attempts - 1)"
                         " WHERE id = ? AND ai_state = 'running'", (record_id,))

    # ----------------------------------------------------------------- storing
    def _store(self, record: Record, base_version: int, document,
               report: CorrectionReport) -> AiState:
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            row = conn.execute("SELECT status, ai_state, version, deleted_at FROM records"
                               " WHERE id = ?", (record.id,)).fetchone()
            current = conn.execute("SELECT MAX(version_no) FROM versions WHERE record_id = ?",
                                   (record.id,)).fetchone()[0] or 0
            if row is None or row["deleted_at"] or row["ai_state"] != "running" \
                    or row["status"] != "needs_review" or current != base_version:
                # a person saved, approved, returned or deleted it meanwhile: leave it alone
                conn.execute("UPDATE records SET ai_state = 'skipped', ai_note = 'person'"
                             " WHERE id = ? AND ai_state = 'running'", (record.id,))
                return AiState.SKIPPED  # (the transaction commits the skip)
            version_no = None
            if report.changed:
                version_no = current + 1
                vid = new_uuid()
                conn.execute(
                    "INSERT INTO versions (uuid, record_id, version_no, source, content_json,"
                    " plain_text, created_by, created_at) VALUES (?, ?, ?, 'ai', ?, ?, NULL, ?)",
                    (vid, record.id, version_no, document.to_json(), document.plain_text(),
                     stamp))
                write_outbox(conn, "version", vid, 1, "insert",
                             {"record_uuid": record.uuid, "version_no": version_no}, stamp)
            self._submit(conn, record, AiState.DONE, report.note, stamp,
                         {"version_no": version_no, **report.to_details()})
        return AiState.DONE

    def attempt_failed(self, record: Record, code: str) -> AiState:
        """Retry later (back of the line), or after the last attempt send it on as read."""
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            row = conn.execute("SELECT ai_state, ai_attempts, status FROM records WHERE id = ?",
                               (record.id,)).fetchone()
            if row is None or row["ai_state"] != "running":
                return AiState(row["ai_state"]) if row else AiState.FAILED
            if row["ai_attempts"] < MAX_ATTEMPTS:
                conn.execute("UPDATE records SET ai_state = 'queued', ai_note = ?,"
                             " queued_at = ? WHERE id = ?",
                             (code, queue_stamp(self.clock()), record.id))
                return AiState.QUEUED
            if row["status"] != "needs_review":
                conn.execute("UPDATE records SET ai_state = 'skipped', ai_note = ?"
                             " WHERE id = ?", (code, record.id))
                return AiState.SKIPPED
            self._submit(conn, record, AiState.FAILED, code, stamp, {"error": code})
        return AiState.FAILED

    def _submit(self, conn, record: Record, state: AiState, note: str | None, stamp: str,
                details: dict[str, object]) -> None:
        """Finish the stage and send the record for approval (no person: submitted_by NULL)."""
        conn.execute(
            "UPDATE records SET ai_state = ?, ai_note = ?,"
            " submitted_at = COALESCE(submitted_at, ?), version = version + 1, updated_at = ?"
            " WHERE id = ?", (str(state), note, stamp, stamp, record.id))
        self.documents._reindex(conn, record.id)
        updated = conn.execute("SELECT version FROM records WHERE id = ?",
                               (record.id,)).fetchone()
        write_audit(conn, None, AuditAction.AI_CORRECT, "record", record.uuid,
                    {"ref_no": record.ref_no, "result": str(state), **details}, at=stamp)
        write_outbox(conn, "record", record.uuid, int(updated[0]), "update",
                     {"status": "needs_review", "ai_state": str(state),
                      "submitted": True}, stamp)


def default_lexicon() -> Lexicon:
    """Word lists inside the Tesseract language files the program uses."""
    tessdata = config.find_tessdata(config.find_tesseract())
    return Lexicon.from_tessdata(tessdata, LEXICON_LANGUAGES)


# --------------------------------------------------------------------------- the model
@dataclass
class ModelStatus:
    """What the System tab shows about the language model."""

    installed: bool
    usable: bool
    reason: str | None   # why it is not used (code), None when usable
    name: str = ""
    total_ram: int = 0
    free_ram: int = 0
    threads: int = 0
    average_seconds: float | None = None


class ModelGate:
    """Decides, record by record, whether the language model may be used; owns the helper.

    The model is not used when: switched off in Settings, energy-saver mode, the pack is not
    installed, the PC has under 6 GB of memory, less than 1.5 GB is free right now, or it
    proved too slow or broken earlier in this session. Then ties stay yellow for the
    approver; the dictionary rule still runs.
    """

    def __init__(self, settings: SettingsService,
                 pack_finder: Callable[[], config.AiPack | None] = config.find_ai_pack,
                 memory: Callable[[], sysinfo.Memory] = sysinfo.memory,
                 helper_factory: Callable[..., ModelHelper] = ModelHelper,
                 idle_close_s: float = 300.0) -> None:
        self.settings = settings
        self.pack_finder = pack_finder
        self.memory = memory
        self.helper_factory = helper_factory
        self.idle_close_s = idle_close_s
        self.helper: ModelHelper | None = None
        self.disabled: str | None = None
        self._failures = 0

    def status(self) -> ModelStatus:
        """Current state for display (does not start anything)."""
        pack = self.pack_finder()
        settings = self.settings.load()
        mem = self.memory()
        reason = self._reason(pack, settings, mem, starting=self.helper is None
                              or not self.helper.running)
        return ModelStatus(installed=pack is not None, usable=reason is None, reason=reason,
                           name=pack.model.stem if pack else "", total_ram=mem.total,
                           free_ram=mem.available,
                           threads=sysinfo.model_threads(settings.ai_cores),
                           average_seconds=self.helper.average_seconds() if self.helper
                           else None)

    def _reason(self, pack, settings, mem: sysinfo.Memory, starting: bool) -> str | None:
        if not settings.ai_model:
            return "model_disabled"
        if settings.energy_saver:
            return "energy_saver"
        if pack is None:
            return "model_missing"
        if mem.total and mem.total < sysinfo.MODEL_MIN_TOTAL_RAM:
            return "low_memory_pc"
        if self.disabled:
            return self.disabled
        if starting and mem.available and mem.available < sysinfo.MODEL_MIN_FREE_RAM:
            return "low_memory"
        return None

    def chooser(self) -> tuple[Chooser | None, str | None]:
        """The model for the next record, or (None, reason)."""
        pack = self.pack_finder()
        settings = self.settings.load()
        threads = sysinfo.model_threads(settings.ai_cores)
        running = self.helper is not None and self.helper.running
        reason = self._reason(pack, settings, self.memory(), starting=not running)
        if reason is not None:
            if reason != "low_memory":
                self.close()
            return None, reason
        assert pack is not None
        if self.helper is None or self.helper.model != pack.model \
                or self.helper.threads != threads:
            self.close()
            self.helper = self.helper_factory(pack.runtime, pack.model, threads)
        return self.helper, None

    def after_record(self, note: str | None) -> None:
        """Learn from how the model did on the last record."""
        helper = self.helper
        if helper is None:
            return
        if helper.too_slow or note == "model_slow":
            self._switch_off("model_slow")
        elif note in ("model_missing", "model_load_failed"):
            self._switch_off(note)
        elif note in ("model_start", "model_timeout", "model_crashed"):
            self._failures += 1
            if self._failures >= GIVE_UP_AFTER_FAILURES:
                self._switch_off("model_failed")
        elif helper.running:
            self._failures = 0

    def _switch_off(self, reason: str) -> None:
        log.warning("Language model switched off for this session (%s)", reason)
        self.disabled = reason
        self.close()

    def close_if_idle(self) -> None:
        """Give the memory back after a few idle minutes."""
        if self.helper is not None and self.helper.running \
                and self.helper.idle_for() > self.idle_close_s:
            self.helper.close()

    def close(self) -> None:
        """End the helper process, if any."""
        if self.helper is not None:
            self.helper.close()


# --------------------------------------------------------------------------- speed test
SPEED_QUESTIONS = (  # synthetic sentences, the kind of tie the model is asked about
    Question("This is to certify that the [[beel]] of the shoe was repaired.",
             ("beel", "beet", "heel")),
    Question("Ipinagkaloob ngayong ika-17 ng Marso sa Barangay [[Bagumbayau]].",
             ("Bagumbayau", "Bagumbayan")),
    Question("The [[offlce]] of the Municipal Civil Registrar keeps the records.",
             ("offlce", "office", "officer")),
    Question("Gihatag kini sa [[opisiua]] sa munisipyo.", ("opisiua", "opisina")),
)


@dataclass(frozen=True)
class SpeedResult:
    """How quickly the language model works on this computer."""

    load_seconds: float
    seconds_per_word: float
    answers_ok: bool  # every answer was one of the choices


def speed_test(pack: config.AiPack, threads: int,
               helper_factory: Callable[..., ModelHelper] = ModelHelper) -> SpeedResult:
    """Start the model once, ask a few synthetic questions, close it (System tab, self-test).

    Raises ChooserStopped when the model cannot be started or answer.
    """
    helper = helper_factory(pack.runtime, pack.model, threads)
    try:
        helper.start()
        answers = [helper.choose(question) for question in SPEED_QUESTIONS]
    finally:
        helper.close()
    return SpeedResult(load_seconds=helper.load_seconds or 0.0,
                       seconds_per_word=helper.average_seconds() or 0.0,
                       answers_ok=all(a in q.options for a, q in
                                      zip(answers, SPEED_QUESTIONS, strict=True)))
