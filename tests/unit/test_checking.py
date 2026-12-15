"""Checking time: the active-time counter, word changes and the checking report."""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

import pytest

from app.data.models import RecordStatus
from app.engine.document import Run
from app.services.checking_service import (
    MAX_SECONDS,
    ActiveTime,
    CheckingService,
    words_changed,
    words_of,
)
from app.services.document_service import RecordMetadata
from app.services.errors import PermissionDeniedError
from tests.conftest import make_users

START = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.UTC)


# --------------------------------------------------------------------------- active time
def test_active_time_counts_work_and_leaves_out_pauses() -> None:
    clock = ActiveTime(pause=120)
    clock.touch(0)
    clock.touch(30)       # +30
    clock.touch(100)      # +70
    clock.touch(400)      # a 300 s pause: not counted
    clock.touch(410)      # +10
    assert clock.seconds == pytest.approx(110)
    clock.stop()          # screen locked
    clock.touch(420)      # a new stretch begins
    clock.touch(425)      # +5
    assert clock.take() == pytest.approx(115)
    assert clock.take() == 0  # counting started again
    clock.touch(500)
    clock.touch(499)      # a clock going backwards adds nothing
    assert clock.seconds == 0


# --------------------------------------------------------------------------- word changes
def test_words_changed_counts_words_changed_or_taken_out() -> None:
    assert words_changed("Republic of the Philippines", "Republic of the Philippines") == 0
    assert words_changed("Republic of tne Philippines", "Republic of the Philippines") == 1
    assert words_changed("a b c d", "a c d") == 1                  # taken out
    assert words_changed("a b", "a b c d") == 0                    # only added
    assert words_changed("", "anything") == 0
    assert words_changed("a b\n\n--- Page 2 ---\n\nc", "a b\n\nc") == 0  # page markers
    assert words_of("Name\tJuan\n--- Page 2 ---\nx") == ["Name", "Juan", "x"]


# --------------------------------------------------------------------------- service
def _read(services, user, tmp_path: Path, samples_dir: Path, name: str, doc_type: str) -> int:
    path = tmp_path / "in" / name
    path.parent.mkdir(exist_ok=True)
    shutil.copy2(samples_dir / name, path)
    record = services.documents.import_record(user, [path], RecordMetadata(doc_type=doc_type))
    assert services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW
    return record.id


def test_record_keeps_time_without_the_person(fake_services, tmp_path, samples_dir) -> None:
    _admin, encoder, _reviewer = make_users(fake_services)
    record_id = _read(fake_services, encoder, tmp_path, samples_dir, "clean_eng_01.png", "")
    checking = fake_services.checking

    assert not checking.record(encoder, record_id, 3.0, START)            # too short
    assert not checking.record(encoder, record_id, float("nan"), START)
    assert not checking.record(encoder, 9999, 60.0, START)                # no such record
    with pytest.raises(PermissionDeniedError):
        checking.record(None, record_id, 60.0, START)
    assert checking.record(encoder, record_id, 90.0, START)
    assert checking.record(encoder, record_id, 10 * MAX_SECONDS, START)  # capped

    with fake_services.db.read() as conn:
        rows = conn.execute("SELECT * FROM checking_sessions ORDER BY id").fetchall()
        outbox = conn.execute("SELECT payload FROM outbox WHERE entity_type ="
                              " 'checking_session'").fetchall()
    assert [r["seconds"] for r in rows] == [90.0, MAX_SECONDS]
    assert {r["role"] for r in rows} == {"encoder"}
    assert rows[0].keys() == ["id", "uuid", "version", "record_id", "role", "seconds",
                              "started_at", "ended_at"]  # nobody named
    assert len(outbox) == 2
    payload = json.loads(outbox[0]["payload"])
    assert set(payload) == {"record_uuid", "role", "seconds", "started_at", "ended_at"}


def test_report_adds_up_approved_records(fake_services, tmp_path, samples_dir) -> None:
    admin, encoder, reviewer = make_users(fake_services)
    docs, checking = fake_services.documents, fake_services.checking
    done = _read(fake_services, encoder, tmp_path, samples_dir, "clean_eng_01.png",
                 "Birth certificate")
    waiting = _read(fake_services, encoder, tmp_path, samples_dir, "clean_eng_02.png", "")

    # the encoder fixes one of the five words read, the reviewer approves
    content = docs.current_version(done).content
    content.blocks[0].runs[-1] = Run("KATIBAYAN", ref="0:4")
    docs.save_draft(encoder, done, content, base_version_no=1)
    assert checking.record(encoder, done, 120.0, START)
    docs.submit_for_review(encoder, done)
    assert checking.record(reviewer, done, 60.0, START)
    docs.approve(reviewer, done)
    assert checking.record(encoder, waiting, 45.0, START)  # not approved yet

    with pytest.raises(PermissionDeniedError):
        checking.report(encoder)
    report = checking.report(admin)
    total = report.total
    assert (total.records, total.pages, total.seconds) == (1, 1, 180.0)
    assert total.minutes_per_page == pytest.approx(3.0)
    assert report.median_minutes_per_page == pytest.approx(3.0)
    assert total.pages_per_hour == pytest.approx(20.0)
    assert (total.words_read, total.auto_changed, total.people_changed) == (5, 0, 1)
    assert total.people_per_100 == pytest.approx(20.0) and total.auto_per_100 == 0
    assert [name for name, _ in report.by_type] == ["Birth certificate"]
    assert report.in_progress == 1

    later = CheckingService(fake_services.db, clock=lambda: dt.datetime.now(dt.UTC)
                            + dt.timedelta(days=40))
    assert later.report(admin, days=30).total.records == 0
    assert later.report(admin).total.records == 1


def test_report_with_nothing_checked(fake_services) -> None:
    admin, _encoder, _reviewer = make_users(fake_services)
    report = fake_services.checking.report(admin)
    assert report.total.records == 0 and report.by_type == []
    assert report.total.minutes_per_page is None and report.median_minutes_per_page is None
    assert report.total.pages_per_hour is None and report.total.people_per_100 is None
