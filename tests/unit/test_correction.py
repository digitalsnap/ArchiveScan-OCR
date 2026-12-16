"""First-in-first-out queues, the correction stage and why it cannot deadlock.

Rules tested (see app/services/correction.py):
1. stages never wait on each other   2. one owner of the model   3. no lock during work
4. time limits                        5. bounded retries          6. crash keeps the place
"""

from __future__ import annotations

import datetime as dt
import random
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app import config, sysinfo
from app.data.db import Database
from app.data.models import AiState, RecordStatus
from app.engine.correct.base import Chooser, Question
from app.engine.correct.lexicon import Lexicon
from app.engine.correct.model_helper import ModelHelper
from app.engine.document import Run
from app.engine.ocr.base import OcrWord
from app.services import correction
from app.services.audit import list_audit
from app.services.correction import CorrectionService, ModelGate
from app.services.document_service import RecordMetadata
from tests.conftest import make_users
from tests.fakes import FakeEngine
from tests.form_photo import font

ROOT = Path(__file__).resolve().parents[2]
WORDS = Lexicon(["Republic", "of", "the", "Philippines", "Katibayan", "heel", "beet"])


class MisreadEngine(FakeEngine):
    """Like FakeEngine, but the unsure word is misread ("Katibayau") and may be slow."""

    def __init__(self, delay: tuple[float, float] = (0.0, 0.0), word: str = "Katibayau"):
        super().__init__()
        self.delay = delay
        self.word = word

    def recognize(self, image, languages: str, dpi: int | None = None) -> list[OcrWord]:
        if self.delay[1]:
            time.sleep(random.uniform(*self.delay))
        words = super().recognize(image, languages, dpi)
        last = words[-1]
        words[-1] = OcrWord(self.word, last.left, last.top, last.width, last.height, last.conf,
                            last.block, last.par, last.line, last.word)
        return words


def _scan(tmp_path: Path) -> Path:
    path = tmp_path / "scan.png"
    if not path.exists():
        image = Image.new("L", (1400, 400), 255)  # wide enough for the fake engine's words
        ImageDraw.Draw(image).text((40, 40), "scan", fill=0, font=font(40))  # not blank
        image.save(path, dpi=(300, 300))
    return path


def _services(make_services, engine) -> object:
    services = make_services(lambda: engine)
    services.correction = CorrectionService(services.db, services.documents,
                                            lexicon_factory=lambda: WORDS)
    return services


def _import(services, encoder, tmp_path: Path, n: int) -> list[int]:
    scan = _scan(tmp_path)
    return [services.documents.import_record(encoder, [scan], RecordMetadata(ref_no=f"R{i:03d}"))
            .id for i in range(n)]


def _ai_state(services, record_id: int) -> AiState:
    return services.documents.get_record(record_id).ai_state


# --------------------------------------------------------------------------- migration
def test_migrating_a_0_3_database_keeps_records_and_versions(tmp_path: Path) -> None:
    old_dir = tmp_path / "migrations-0.3"
    old_dir.mkdir()
    shutil.copy(config.migrations_dir() / "0001_initial.sql", old_dir)
    old = Database(tmp_path / "a.db", old_dir)
    assert old.migrate() == 1
    with old.transaction() as conn:
        conn.execute("INSERT INTO records (uuid, ref_no, status, record_dir, created_at,"
                     " updated_at) VALUES ('u1', 'R1', 'needs_review', 'x', '2024-01-02T00:00:00"
                     "+00:00', '2024-01-02T00:00:00+00:00')")
        conn.execute("INSERT INTO versions (uuid, record_id, version_no, source, content_json,"
                     " plain_text, created_at) VALUES ('v1', 1, 1, 'ocr', '{}', 'text', 'now')")
    new = Database(tmp_path / "a.db")
    assert new.migrate() == 7
    with new.read() as conn:
        row = conn.execute("SELECT queued_at, ai_state, created_at FROM records").fetchone()
        assert row["queued_at"] == row["created_at"] and row["ai_state"] == "none"
        assert conn.execute("SELECT plain_text FROM versions").fetchone()[0] == "text"
    with new.transaction() as conn:
        conn.execute("INSERT INTO versions (uuid, record_id, version_no, source, content_json,"
                     " plain_text, created_at) VALUES ('v2', 1, 2, 'ai', '{}', 't', 'now')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE records SET ai_state = 'thinking'")


# --------------------------------------------------------------------------- OCR order
def test_ocr_queue_is_first_in_first_out_and_retry_goes_to_the_back(make_services,
                                                                     tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    _, encoder, _ = make_users(services)
    ids = _import(services, encoder, tmp_path, 4)
    assert services.processing.pending_ids() == ids
    with services.db.transaction() as conn:  # the first one failed earlier
        conn.execute("UPDATE records SET status = 'failed' WHERE id = ?", (ids[0],))
    services.documents.retry(encoder, ids[0])
    assert services.processing.pending_ids() == ids[1:] + ids[:1]


# --------------------------------------------------------------------------- office words
def test_the_office_word_list_fixes_a_misread_place_name(make_services, tmp_path) -> None:
    from app.services.settings_service import AppSettings

    services = _services(make_services, MisreadEngine(word="Bagumbayau"))
    services.correction = CorrectionService(services.db, services.documents,
                                            lexicon_factory=lambda: WORDS,
                                            settings=services.settings)
    admin, encoder, _ = make_users(services)
    settings = services.settings.load()
    services.settings.save(admin, AppSettings(**{
        **settings.__dict__, "office_words": ["Brgy. Bagumbayan", "  Juana  Santos "]}))
    (rid,) = _import(services, encoder, tmp_path, 1)
    services.processing.process_record(rid)
    record = services.correction.claim_next()
    assert services.correction.run(record) == AiState.DONE
    version = services.documents.current_version(rid)
    changed = [(r.text, r.ai_from) for b in version.content.blocks for r in b.runs if r.ai_from]
    assert changed == [("Bagumbayan", "Bagumbayau")]
    words = services.correction.local_words()
    assert "juana" in words and "Santos" in words.forms("santos")
    assert services.correction.local_words() is words  # kept until the list changes
    entry = next(e for e in list_audit(services.db) if e.action == "settings_change")
    assert entry.details["office_words"] == {"count": 2}


def test_words_of_approved_records_are_added_not_read_all_again(make_services, tmp_path,
                                                                monkeypatch) -> None:
    services = _services(make_services, FakeEngine())
    _, encoder, reviewer = make_users(services)
    day = [dt.datetime(2027, 1, 4, 8, tzinfo=dt.UTC)]
    services.documents.clock = lambda: day[0]
    ids = _import(services, encoder, tmp_path, 3)
    for rid in ids:
        services.processing.process_record(rid)

    def approve(rid: int, word: str) -> None:
        day[0] += dt.timedelta(minutes=1)
        content = services.documents.current_version(rid).content
        content.blocks.append(content.blocks[-1].__class__("paragraph", [Run(word)]))
        version = services.documents.current_version(rid).version_no
        services.documents.save_draft(encoder, rid, content, base_version_no=version)
        services.documents.submit_for_review(encoder, rid)
        services.documents.approve(reviewer, rid)

    read: list[int] = []
    texts = services.correction._approved_texts

    def counting(conn, after=""):
        rows = texts(conn, after)
        read.append(len(rows))
        return rows

    monkeypatch.setattr(services.correction, "_approved_texts", counting)
    approve(ids[0], "Magdiwang")
    first = services.correction.archive_words()
    approve(ids[1], "Kabihasnan")
    second = services.correction.archive_words()
    assert read == [1, 1]  # the second time only the new record
    assert second is not first and "magdiwang" in second and "kabihasnan" in second
    assert "kabihasnan" not in first  # in use by others: never changed
    services.documents.reopen(reviewer, ids[0])
    approve(ids[2], "Sandigan")
    third = services.correction.archive_words()  # as many records, but not the same ones
    assert read[-1] == 2 and "sandigan" in third and "magdiwang" not in third


def test_word_lists_are_put_away_when_nothing_is_corrected(make_services, monkeypatch) -> None:
    services = _services(make_services, FakeEngine())
    loads: list[int] = []
    services.correction._lexicon_factory = lambda: loads.append(1) or Lexicon(["bayan"])
    first = services.correction.lexicon()
    services.correction.forget_if_idle()
    assert services.correction.lexicon() is first and loads == [1]  # used just now
    monkeypatch.setattr(correction, "LEXICON_IDLE_S", -1.0)
    services.correction.forget_if_idle()
    assert "bayan" in services.correction.lexicon() and loads == [1, 1]


# --------------------------------------------------------------------------- correction stage
def test_correction_fixes_sends_for_approval_and_audits(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    _, encoder, reviewer = make_users(services)
    (rid,) = _import(services, encoder, tmp_path, 1)
    assert services.processing.process_record(rid) == RecordStatus.NEEDS_REVIEW
    assert _ai_state(services, rid) == AiState.QUEUED
    record = services.correction.claim_next()
    assert record.id == rid and record.ai_state == AiState.RUNNING
    assert services.correction.run(record) == AiState.DONE

    record = services.documents.get_record(rid)
    assert record.status == RecordStatus.NEEDS_REVIEW and record.submitted_at
    assert record.submitted_by is None  # sent by the correction stage, not a person
    version = services.documents.current_version(rid)
    assert version.source == "ai" and "Katibayan" in version.plain_text
    changed = [r for b in version.content.blocks for r in b.runs if r.ai_from]
    assert [(r.text, r.ai_from) for r in changed] == [("Katibayan", "Katibayau")]
    entry = next(e for e in list_audit(services.db) if e.action == "ai_correct")
    assert entry.username is None and entry.details["changed_by_dictionary"] == 1
    assert "Katibayau" not in str(entry.details)  # counts only, never record text
    services.documents.approve(reviewer, rid)


def test_correction_off_keeps_the_manual_flow(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    admin, encoder, _ = make_users(services)
    settings = services.settings.load()
    settings.auto_correct = False
    services.settings.save(admin, settings)
    (rid,) = _import(services, encoder, tmp_path, 1)
    services.processing.process_record(rid)
    assert _ai_state(services, rid) == AiState.NONE
    assert services.correction.claim_next() is None


def test_a_person_first_means_correction_leaves_it_alone(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    _, encoder, _ = make_users(services)
    first, second = _import(services, encoder, tmp_path, 2)
    for rid in (first, second):
        services.processing.process_record(rid)
    # saved by a person while still waiting in line
    version = services.documents.current_version(first)
    services.documents.save_draft(encoder, first, version.content, version.version_no)
    assert _ai_state(services, first) == AiState.SKIPPED
    # saved by a person while being corrected
    record = services.correction.claim_next()
    assert record.id == second
    version = services.documents.current_version(second)
    services.documents.save_draft(encoder, second, version.content, version.version_no)
    assert services.correction.run(record) == AiState.SKIPPED
    assert services.documents.current_version(second).source == "edit"
    assert services.documents.get_record(second).submitted_at is None


def test_failures_retry_once_at_the_back_then_go_on_as_read(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    _, encoder, _ = make_users(services)
    ids = _import(services, encoder, tmp_path, 3)
    for rid in ids:
        services.processing.process_record(rid)
    broken = CorrectionService(services.db, services.documents,
                               lexicon_factory=lambda: (_ for _ in ()).throw(RuntimeError))
    record = broken.claim_next()
    assert record.id == ids[0]
    assert broken.run(record) == AiState.QUEUED           # attempt 1: back of the line
    assert [broken.claim_next().id for _ in range(2)] == ids[1:]
    record = broken.claim_next()
    assert record.id == ids[0]
    assert broken.run(record) == AiState.FAILED           # attempt 2: sent on as read
    record = services.documents.get_record(ids[0])
    assert record.submitted_at and record.ai_note == "unexpected"


def test_crash_mid_correction_keeps_the_place_in_line(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    _, encoder, _ = make_users(services)
    ids = _import(services, encoder, tmp_path, 3)
    for rid in ids:
        services.processing.process_record(rid)
    assert services.correction.claim_next().id == ids[0]  # ... then the power goes off
    assert services.processing.recover_interrupted() == []
    assert _ai_state(services, ids[0]) == AiState.QUEUED
    assert [services.correction.claim_next().id for _ in ids] == ids
    assert any(e.details.get("stage") == "correction" for e in list_audit(services.db))


def test_a_crash_does_not_use_up_an_attempt(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    _, encoder, _ = make_users(services)
    [rid] = _import(services, encoder, tmp_path, 1)
    services.processing.process_record(rid)
    for _ in range(3):  # three power cuts in a row while it is being corrected
        assert services.correction.claim_next().id == rid
        services.processing.recover_interrupted()
    broken = CorrectionService(services.db, services.documents,
                               lexicon_factory=lambda: (_ for _ in ()).throw(RuntimeError))
    assert broken.run(broken.claim_next()) == AiState.QUEUED  # still a second chance


def test_an_error_after_claiming_does_not_leave_the_record_running(qtbot, make_services,
                                                                  tmp_path) -> None:
    from app.services.job_manager import JobManager

    services = _services(make_services, MisreadEngine())
    _, encoder, _ = make_users(services)
    [rid] = _import(services, encoder, tmp_path, 1)
    services.processing.process_record(rid)

    class LockedGate(_FixedGate):  # e.g. the archive is busy on another PC
        def chooser(self):
            raise sqlite3.OperationalError("database is locked")

    manager = JobManager(services.processing, workers=1, correction=services.correction,
                         gate=LockedGate(services.settings, _SlowTie()))
    finished: list[str] = []
    manager.correction_finished.connect(lambda _rid, state: finished.append(state))
    manager.start_correction()
    qtbot.waitUntil(lambda: len(finished) == 2, timeout=30_000)  # tried twice, then sent on
    manager.shutdown()
    record = services.documents.get_record(rid)
    assert finished == ["queued", "failed"]
    assert record.ai_state == AiState.FAILED and record.submitted_at
    assert manager.correcting_id() is None and not manager.is_busy()


# --------------------------------------------------------------------------- the model gate
class _FakeHelper(ModelHelper):
    def __init__(self, runtime, model, threads):
        super().__init__(runtime, model, threads,
                         command=lambda *_: ([sys.executable, "-m", "tests.fake_model_helper",
                                              "last"], ROOT))


def _gate(services, tmp_path, total=8, free=4, pack=True) -> ModelGate:
    found = config.AiPack(tmp_path, tmp_path / "model.gguf") if pack else None
    return ModelGate(services.settings, pack_finder=lambda: found,
                     memory=lambda: sysinfo.Memory(total * sysinfo.GIB, free * sysinfo.GIB),
                     helper_factory=_FakeHelper)


def test_model_gate_keeps_the_model_off_where_it_does_not_fit(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    admin, _, _ = make_users(services)
    assert _gate(services, tmp_path).chooser()[1] is None
    assert _gate(services, tmp_path, pack=False).chooser() == (None, "model_missing")
    assert _gate(services, tmp_path, total=4).chooser() == (None, "low_memory_pc")
    assert _gate(services, tmp_path, free=1).chooser() == (None, "low_memory")
    settings = services.settings.load()
    settings.energy_saver = True
    services.settings.save(admin, settings)
    assert _gate(services, tmp_path).chooser() == (None, "energy_saver")
    settings.energy_saver, settings.ai_model = False, False
    services.settings.save(admin, settings)
    assert _gate(services, tmp_path).chooser() == (None, "model_disabled")


def test_model_gate_switches_off_a_slow_or_broken_model(make_services, tmp_path) -> None:
    services = _services(make_services, MisreadEngine())
    gate = _gate(services, tmp_path)
    helper, _ = gate.chooser()
    helper.too_slow = True
    gate.after_record(None)
    assert gate.chooser() == (None, "model_slow")
    gate = _gate(services, tmp_path)
    gate.chooser()
    for _ in range(3):
        gate.after_record("model_timeout")
    assert gate.chooser() == (None, "model_failed")


# --------------------------------------------------------------------------- whole pipeline
class _SlowTie(Chooser):
    """Answers ties after a short random wait; counts concurrent use (must stay 1)."""

    name = "fake-model"

    def __init__(self) -> None:
        self.inside = 0
        self.most_inside = 0
        self.lock = threading.Lock()

    def choose(self, question: Question) -> str:
        with self.lock:
            self.inside += 1
            self.most_inside = max(self.most_inside, self.inside)
        time.sleep(random.uniform(0, 0.01))
        with self.lock:
            self.inside -= 1
        return question.options[-1]


class _FixedGate(ModelGate):
    def __init__(self, settings, chooser: Chooser) -> None:
        super().__init__(settings)
        self.fixed = chooser

    def chooser(self):
        return self.fixed, None

    def after_record(self, note) -> None:
        pass

    def close(self) -> None:
        pass


@pytest.mark.slow
def test_fifty_records_two_readers_one_corrector_all_finish_in_order(qtbot, make_services,
                                                                     tmp_path) -> None:
    from app.services.job_manager import JobManager

    random.seed(3)
    services = _services(make_services, MisreadEngine(delay=(0.0, 0.05), word="beel"))
    _, encoder, _ = make_users(services)
    ids = _import(services, encoder, tmp_path, 50)
    claimed: list[int] = []
    out_of_order: list[tuple[int, int]] = []
    original_claim = services.correction.claim_next

    def claim_next():
        with services.db.read() as conn:
            waiting = [r[0] for r in conn.execute(
                "SELECT id FROM records WHERE ai_state = 'queued' ORDER BY queued_at, id")]
        record = original_claim()
        if record is not None:
            claimed.append(record.id)
            # the oldest waiting record, or one even older that finished reading just now
            if waiting and record.id > waiting[0]:
                out_of_order.append((record.id, waiting[0]))
        return record

    services.correction.claim_next = claim_next
    tie = _SlowTie()
    manager = JobManager(services.processing, workers=2, correction=services.correction,
                         gate=_FixedGate(services.settings, tie))
    corrected: list[int] = []
    manager.correction_finished.connect(lambda rid, _state: corrected.append(rid))

    # both stages at once: every record finishes, nothing waits for ever
    assert manager.enqueue(services.processing.pending_ids()) == 50
    manager.start_correction()
    qtbot.waitUntil(lambda: len(corrected) == 50, timeout=180_000)
    assert sorted(claimed) == ids and tie.most_inside == 1
    records = [services.documents.get_record(i) for i in ids]
    assert all(r.ai_state == AiState.DONE and r.submitted_at for r in records)
    assert not out_of_order  # each claim took the oldest record ready at that moment
    manager.shutdown()


@pytest.mark.slow
def test_correction_waits_its_turn_strictly_in_import_order(qtbot, make_services,
                                                           tmp_path) -> None:
    from app.services.job_manager import JobManager

    services = _services(make_services, MisreadEngine(delay=(0.0, 0.03)))
    _, encoder, _ = make_users(services)
    ids = _import(services, encoder, tmp_path, 12)
    manager = JobManager(services.processing, workers=2, correction=services.correction,
                         gate=_FixedGate(services.settings, _SlowTie()))
    finished: list[int] = []
    manager.job_finished.connect(lambda rid, _s: finished.append(rid))
    manager.enqueue_pending()
    qtbot.waitUntil(lambda: len(finished) == 12, timeout=60_000)
    corrected: list[int] = []
    manager.correction_finished.connect(lambda rid, _state: corrected.append(rid))
    manager.start_correction()
    qtbot.waitUntil(lambda: len(corrected) == 12, timeout=60_000)
    assert corrected == ids
    manager.shutdown()


@pytest.mark.slow
def test_a_hanging_model_is_timed_out_and_the_line_keeps_moving(qtbot, make_services,
                                                               tmp_path) -> None:
    from app.services.job_manager import JobManager

    services = _services(make_services, MisreadEngine(word="beel"))
    _, encoder, _ = make_users(services)
    ids = _import(services, encoder, tmp_path, 3)
    for rid in ids:
        services.processing.process_record(rid)

    class HangingHelper(ModelHelper):
        def __init__(self, runtime, model, threads):
            super().__init__(runtime, model, threads, answer_timeout=1.0,
                             command=lambda *_: ([sys.executable, "-m",
                                                  "tests.fake_model_helper", "hang"], ROOT))

    gate = ModelGate(services.settings,
                     pack_finder=lambda: config.AiPack(tmp_path, tmp_path / "m.gguf"),
                     memory=lambda: sysinfo.Memory(16 * sysinfo.GIB, 8 * sysinfo.GIB),
                     helper_factory=HangingHelper)
    manager = JobManager(services.processing, workers=1, correction=services.correction,
                         gate=gate)
    corrected: list[int] = []
    manager.correction_finished.connect(lambda rid, _state: corrected.append(rid))
    manager.start_correction()
    qtbot.waitUntil(lambda: len(corrected) == 3, timeout=60_000)
    notes = [services.documents.get_record(i).ai_note for i in ids]
    assert notes == ["model_timeout", "model_timeout", "model_timeout"]
    assert gate.disabled == "model_failed"  # three failures in a row: off for this session
    assert all(services.documents.get_record(i).submitted_at for i in ids)
    assert manager.shutdown(wait_ms=10_000)
