"""The scanner folder: new scans are imported once, when complete, and moved away."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.services.audit import AuditAction, list_audit
from app.services.document_service import RecordMetadata
from app.services.errors import ValidationError
from app.services.folder_watch import (
    IMPORTED,
    SETTLE_S,
    FolderWatch,
    FolderWatcher,
    check_folder,
    move_to_imported,
)
from tests.conftest import make_users
from tests.form_photo import font


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _scan(path: Path, text: str = "Barangay Clearance") -> Path:
    page = Image.new("L", (1400, 400), 255)
    ImageDraw.Draw(page).text((40, 40), text, fill=0, font=font(40))
    path.parent.mkdir(parents=True, exist_ok=True)
    page.save(path, dpi=(300, 300))
    return path


def _settled(watch: FolderWatch, clock: Clock) -> list[Path]:
    """Look twice, far enough apart for complete files to count as ready."""
    watch.ready()
    clock.now += SETTLE_S + 1
    return watch.ready()


def test_a_file_is_taken_only_once_it_stops_changing(tmp_path) -> None:
    clock = Clock()
    watch = FolderWatch(tmp_path, clock)
    scan = _scan(tmp_path / "scan-0001.png")
    (tmp_path / "scan-0002.png.part").write_bytes(b"still coming")
    (tmp_path / "~lock.png").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("not a scan")
    (tmp_path / "sub").mkdir()
    _scan(tmp_path / "sub" / "deeper.png")
    assert watch.ready() == []                     # first look: not yet known to be complete
    clock.now += 1
    assert watch.ready() == []                     # unchanged, but not long enough
    with scan.open("ab") as growing:               # the scanner is still writing it
        growing.write(b"\0" * 10)
    clock.now += SETTLE_S + 1
    assert watch.ready() == []                     # changed since: wait again
    clock.now += SETTLE_S + 1
    assert watch.ready() == [scan]


def test_an_empty_file_is_never_ready(tmp_path) -> None:
    clock = Clock()
    watch = FolderWatch(tmp_path, clock)
    (tmp_path / "empty.pdf").write_bytes(b"")
    assert _settled(watch, clock) == []


def test_a_name_clash_in_imported_gets_a_number(tmp_path) -> None:
    first = _scan(tmp_path / "scan.png")
    assert move_to_imported(first) == tmp_path / IMPORTED / "scan.png"
    second = _scan(tmp_path / "scan.png", "Second")
    assert move_to_imported(second) == tmp_path / IMPORTED / "scan (2).png"
    assert not (tmp_path / "scan.png").exists()


def test_the_folder_must_exist_and_be_outside_the_archive(tmp_path) -> None:
    archive = tmp_path / "archive"
    (archive / "inbox").mkdir(parents=True)
    scanner = tmp_path / "scanner"
    scanner.mkdir()
    assert check_folder("", archive) is None
    assert check_folder(f"  {scanner}  ", archive) == scanner.resolve()
    for folder, code in ((tmp_path / "nope", "watch_folder_missing"),
                         (archive, "watch_folder_in_archive"),
                         (archive / "inbox", "watch_folder_in_archive")):
        with pytest.raises(ValidationError) as error:
            check_folder(str(folder), archive)
        assert error.value.code == code


def _watcher(services, folder: Path, clock: Clock) -> tuple[FolderWatcher, list, list]:
    watcher = FolderWatcher(services.documents, services.settings)
    watcher.set_folder(folder)
    watcher._watch = FolderWatch(folder, clock)  # the test's clock
    imported: list[list[int]] = []
    problems: list[tuple[str, str]] = []
    watcher.imported.connect(imported.append)
    watcher.problem.connect(lambda code, name: problems.append((code, name)))
    return watcher, imported, problems


def test_new_scans_become_records_and_are_moved(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    folder = tmp_path / "scanner"
    folder.mkdir()
    clock = Clock()
    watcher, imported, problems = _watcher(services, folder, clock)
    first = _scan(folder / "Juan dela Cruz.png", "First page")
    second = _scan(folder / "scan-0002.png", "Second page")
    os.utime(first, ns=(1, 1_000_000_000))          # the older scan comes first
    watcher._actor = encoder                        # the test looks, not the thread
    assert watcher.poll() == []
    clock.now += SETTLE_S + 1
    ids = watcher.poll()
    assert len(ids) == 2 and imported == [ids] and problems == []
    records = [services.documents.get_record(i) for i in ids]
    assert [r.title for r in records] == ["Juan dela Cruz", "scan-0002"]
    assert all(r.status.value == "imported" for r in records)
    assert sorted(p.name for p in (folder / IMPORTED).iterdir()) == [
        "Juan dela Cruz.png", "scan-0002.png"]
    assert not first.exists() and not second.exists()
    entries = [e for e in list_audit(services.db) if e.action == AuditAction.IMPORT]
    assert len(entries) == 2 and all(e.details["via"] == "scanner_folder" for e in entries)
    assert all("Juan" not in str(e.details) for e in entries)  # no file names in the log


def test_a_file_already_in_the_archive_is_only_moved(fake_services, tmp_path) -> None:
    services = fake_services
    admin, encoder, _ = make_users(services)
    folder = tmp_path / "scanner"
    folder.mkdir()
    clock = Clock()
    watcher, imported, _ = _watcher(services, folder, clock)
    watcher._actor = encoder
    scan = _scan(folder / "scan.png")
    record = services.documents.import_record(encoder, [scan], RecordMetadata(ref_no="SF-001"))
    services.documents.delete_record(admin, record.id)  # deleted records count too
    _settled(watcher._watch, clock)
    clock.now += SETTLE_S + 1
    assert watcher.poll() == [] and imported == []
    assert (folder / IMPORTED / "scan.png").is_file() and not scan.exists()


def test_a_file_that_cannot_be_moved_is_not_imported_twice(fake_services, tmp_path,
                                                          monkeypatch) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    folder = tmp_path / "scanner"
    folder.mkdir()
    clock = Clock()
    watcher, imported, _ = _watcher(services, folder, clock)
    watcher._actor = encoder
    _scan(folder / "scan.png")

    def locked(_path: Path) -> Path:
        raise PermissionError("open in another program")

    monkeypatch.setattr("app.services.folder_watch.move_to_imported", locked)
    watcher.poll()
    clock.now += SETTLE_S + 1
    assert len(watcher.poll()) == 1
    for _ in range(3):
        clock.now += SETTLE_S + 1
        assert watcher.poll() == []
    assert len(imported) == 1 and (folder / "scan.png").exists()


def test_an_unreadable_file_is_reported_once(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    folder = tmp_path / "scanner"
    folder.mkdir()
    clock = Clock()
    watcher, imported, problems = _watcher(services, folder, clock)
    watcher._actor = encoder
    bad = folder / "broken.pdf"
    bad.write_bytes(b"%PDF-1.4 not really")
    watcher.poll()
    for _ in range(3):
        clock.now += SETTLE_S + 1
        watcher.poll()
    assert problems == [("scan_unreadable", "broken.pdf")] and imported == []
    assert bad.exists()                            # left for a person to look at
    bad.write_bytes(_scan(tmp_path / "fixed.png").read_bytes())  # replaced with a good scan
    bad.rename(folder / "fixed.png")
    watcher.poll()
    clock.now += SETTLE_S + 1
    assert len(watcher.poll()) == 1


def test_a_missing_folder_is_reported_once(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    folder = tmp_path / "scanner"
    folder.mkdir()
    watcher, _, problems = _watcher(services, folder, Clock())
    watcher._actor = encoder
    folder.rmdir()
    watcher.poll()
    watcher.poll()
    assert problems == [("watch_folder_missing", "")]


def test_the_thread_starts_and_stops(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    watcher = FolderWatcher(services.documents, services.settings, poll_s=0.05)
    watcher.set_folder(tmp_path)
    watcher.start(encoder)
    assert watcher._thread is not None and watcher._thread.is_alive()
    watcher.stop()
    assert watcher._thread is None

