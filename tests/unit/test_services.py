"""Service-level flow: import -> OCR -> review -> approve -> export -> search, crash-resume,
original-file integrity, permissions, outbox and the background job queue."""

from __future__ import annotations

import itertools
import json
import os
import shutil
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from PIL import Image, ImageDraw

from app.data.models import RecordStatus
from app.engine.document import Run
from app.fsutil import TMP_MARKER, sha256_file
from app.services.audit import list_audit
from app.services.document_service import RecordMetadata
from app.services.errors import (
    ConflictError,
    InvalidStateError,
    PermissionDeniedError,
    ValidationError,
)
from app.services.processing import page_stem
from tests.conftest import make_users
from tests.fakes import FakeEngine

ROOT = Path(__file__).resolve().parents[2]


def _copy_sample(samples_dir: Path, tmp_path: Path, name: str) -> Path:
    dest = tmp_path / "scanner-output" / name
    dest.parent.mkdir(exist_ok=True)
    shutil.copy2(samples_dir / name, dest)
    return dest


def _multipage_tiff(samples_dir: Path, tmp_path: Path, pages: int) -> Path:
    names = ["clean_eng_01.png", "clean_fil_01.png", "clean_eng_02.png", "clean_fil_02.png"]
    frames = [Image.open(samples_dir / names[i % len(names)]).convert("L") for i in range(pages)]
    path = tmp_path / "scanner-output" / f"bundle-{pages}.tif"
    path.parent.mkdir(exist_ok=True)
    frames[0].save(path, save_all=True, append_images=frames[1:], compression="tiff_lzw",
                   dpi=(300, 300))
    return path


# --------------------------------------------------------------------------- import
def test_import_copies_original_read_only_and_never_touches_source(
        fake_services, samples_dir, tmp_path) -> None:
    _admin, encoder, _ = make_users(fake_services)
    source = _copy_sample(samples_dir, tmp_path, "clean_eng_01.png")
    before = (sha256_file(source), source.stat().st_mtime_ns)
    record = fake_services.documents.import_record(
        encoder, [source], RecordMetadata(ref_no="LCR/2024/0001", title="Birth cert",
                                          doc_date="2024-03-01", tags=["birth"]))
    assert record.status == RecordStatus.IMPORTED and record.page_count == 1
    assert record.record_dir == "records/2024/LCR-2024-0001"
    page = fake_services.documents.pages(record.id)[0]
    copy = fake_services.documents.abs_path(page.source_file)
    assert copy.is_file() and copy.parent.name == "original"
    assert not os.access(copy, os.W_OK)
    assert page.source_sha256 == before[0] == sha256_file(copy)
    assert (sha256_file(source), source.stat().st_mtime_ns) == before


def test_multipage_files_become_pages_in_order(fake_services, samples_dir, tmp_path) -> None:
    _, encoder, _ = make_users(fake_services)
    tiff = _multipage_tiff(samples_dir, tmp_path, 3)
    png = _copy_sample(samples_dir, tmp_path, "clean_fil_02.png")
    record = fake_services.documents.import_record(encoder, [tiff, png], RecordMetadata())
    pages = fake_services.documents.pages(record.id)
    assert [(p.page_no, p.source_page_index) for p in pages] == [(1, 0), (2, 1), (3, 2), (4, 0)]
    assert record.ref_no.startswith("AS-") and record.ref_no.endswith("00001")


def test_import_each_and_unique_reference(fake_services, samples_dir, tmp_path) -> None:
    _, encoder, _ = make_users(fake_services)
    files = [_copy_sample(samples_dir, tmp_path, n) for n in ("clean_eng_01.png",
                                                              "clean_fil_01.png")]
    records = fake_services.documents.import_each(encoder, files,
                                                  RecordMetadata(ref_no="TAX-77"))
    assert [r.ref_no for r in records] == ["TAX-77-1", "TAX-77-2"]
    assert records[0].title == "clean_eng_01"
    with pytest.raises(ValidationError) as err:
        fake_services.documents.import_record(encoder, files[:1], RecordMetadata(ref_no="TAX-77-1"))
    assert err.value.code == "ref_no_taken"


def test_import_rejects_unsupported_and_bad_metadata(fake_services, tmp_path) -> None:
    _, encoder, _ = make_users(fake_services)
    bad = tmp_path / "notes.docx"
    bad.write_bytes(b"PK")
    with pytest.raises(ValidationError):
        fake_services.documents.import_record(encoder, [bad], RecordMetadata())
    with pytest.raises(ValidationError):
        RecordMetadata(doc_date="31/12/2024").normalised()
    assert not list((fake_services.archive_root / "records").rglob("*.docx"))


# --------------------------------------------------------------------------- workflow
def test_review_workflow_permissions_and_conflicts(fake_services, samples_dir, tmp_path) -> None:
    _admin, encoder, reviewer = make_users(fake_services)
    docs = fake_services.documents
    record = docs.import_record(encoder, [_copy_sample(samples_dir, tmp_path,
                                                       "clean_eng_01.png")], RecordMetadata())
    assert fake_services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW
    version = docs.current_version(record.id)
    assert version.version_no == 1 and version.source == "ocr"
    assert version.content.weak_count() == 1  # "Katibayan" at 52 %

    with pytest.raises(InvalidStateError):  # nothing to reopen yet
        docs.reopen(reviewer, record.id)
    content = version.content
    content.blocks[0].runs[-1] = Run("KATIBAYAN", ref="0:4", weak=False)
    saved = docs.save_draft(encoder, record.id, content, base_version_no=1)
    assert saved.version_no == 2
    with pytest.raises(ConflictError):
        docs.save_draft(encoder, record.id, content, base_version_no=1)

    docs.submit_for_review(encoder, record.id)
    with pytest.raises(PermissionDeniedError):
        docs.approve(encoder, record.id)
    with pytest.raises(ValidationError):
        docs.return_with_note(reviewer, record.id, "   ")
    returned = docs.return_with_note(reviewer, record.id, "Please check the date on line 3.")
    assert returned.status == RecordStatus.RETURNED and returned.status_note
    docs.submit_for_review(encoder, record.id)
    approved = docs.approve(reviewer, record.id)
    assert approved.status == RecordStatus.APPROVED and approved.approved_by == reviewer.id
    with pytest.raises(InvalidStateError):
        docs.save_draft(encoder, record.id, content, base_version_no=2)
    assert docs.reopen(reviewer, record.id).status == RecordStatus.NEEDS_REVIEW


def test_failed_ocr_can_be_retried(make_services, samples_dir, tmp_path) -> None:
    engine = FakeEngine(fail=True)
    services = make_services(lambda: engine)
    _, encoder, _ = make_users(services)
    record = services.documents.import_record(
        encoder, [_copy_sample(samples_dir, tmp_path, "clean_eng_01.png")], RecordMetadata())
    assert services.processing.process_record(record.id) == RecordStatus.FAILED
    failed = services.documents.get_record(record.id)
    assert failed.error == "ocr_failed" and failed.attempts == 1
    engine.fail = False
    assert services.documents.retry(encoder, record.id).status == RecordStatus.IMPORTED
    assert services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW
    assert services.documents.get_record(record.id).attempts == 2


def test_tampered_original_is_detected(fake_services, samples_dir, tmp_path) -> None:
    _, encoder, _ = make_users(fake_services)
    record = fake_services.documents.import_record(
        encoder, [_copy_sample(samples_dir, tmp_path, "clean_eng_01.png")], RecordMetadata())
    copy = fake_services.documents.abs_path(fake_services.documents.pages(record.id)[0]
                                            .source_file)
    os.chmod(copy, stat.S_IWRITE | stat.S_IREAD)
    with open(copy, "ab") as handle:
        handle.write(b"tampered")
    assert fake_services.processing.process_record(record.id) == RecordStatus.FAILED
    assert fake_services.documents.get_record(record.id).error == "original_changed"
    assert not fake_services.documents.verify_originals(record.id)[0][1]


def test_soft_delete_hides_record_but_keeps_files(fake_services, samples_dir, tmp_path) -> None:
    admin, encoder, _ = make_users(fake_services)
    record = fake_services.documents.import_record(
        encoder, [_copy_sample(samples_dir, tmp_path, "clean_eng_01.png")],
        RecordMetadata(title="Unique deletable title"))
    assert fake_services.documents.search("deletable")
    with pytest.raises(PermissionDeniedError):
        fake_services.documents.delete_record(encoder, record.id)
    fake_services.documents.delete_record(admin, record.id)
    assert fake_services.documents.list_records() == []
    assert fake_services.documents.search("deletable") == []
    assert fake_services.documents.record_path(record).joinpath("original").is_dir()
    assert any(e.action == "delete" for e in list_audit(fake_services.db))


def test_every_change_writes_outbox_with_uuid_and_version(fake_services, samples_dir,
                                                          tmp_path) -> None:
    _, encoder, _ = make_users(fake_services)
    record = fake_services.documents.import_record(
        encoder, [_copy_sample(samples_dir, tmp_path, "clean_eng_01.png")], RecordMetadata())
    fake_services.processing.process_record(record.id)
    fake_services.documents.submit_for_review(encoder, record.id)
    with fake_services.db.read() as conn:
        rows = conn.execute("SELECT entity_type, entity_uuid, entity_version, operation"
                            " FROM outbox WHERE entity_uuid = ? ORDER BY id",
                            (record.uuid,)).fetchall()
    assert next(r["operation"] for r in rows) == "insert"
    versions = [r["entity_version"] for r in rows]
    assert versions == sorted(versions) and len(rows) >= 4
    final = fake_services.documents.get_record(record.id)
    assert versions[-1] == final.version


# --------------------------------------------------------------------------- real OCR flow
@pytest.mark.ocr
def test_full_flow_import_ocr_approve_export_search(real_services, samples_dir, tmp_path):
    services = real_services
    _admin, encoder, reviewer = make_users(services)
    source = _copy_sample(samples_dir, tmp_path, "clean_fil_01.png")
    source_hash = sha256_file(source)
    record = services.documents.import_record(
        encoder, [source], RecordMetadata(ref_no="BRGY-2024-015", title="Katibayan",
                                          doc_type="Certificate", office="Barangay Malinis",
                                          tags=["residency"], language="eng+fil"))
    assert services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW

    page = services.documents.pages(record.id)[0]
    assert page.display_path and services.documents.abs_path(page.display_path).is_file()
    ocr = services.documents.latest_ocr(page.id)
    assert ocr.engine.startswith("tesseract") and len(ocr.words) > 50
    assert services.documents.search("naninirahan")[0].record.id == record.id

    content = services.documents.current_version(record.id).content
    content.blocks.append(content.blocks[-1].__class__("paragraph", [Run("Sinuri ni encoder1.")]))
    services.documents.save_draft(encoder, record.id, content, base_version_no=1)
    services.documents.submit_for_review(encoder, record.id)

    draft = services.exports.export(encoder, record.id, ("docx",))
    assert draft.record.status == RecordStatus.NEEDS_REVIEW
    services.documents.approve(reviewer, record.id)
    result = services.exports.export(reviewer, record.id, ("docx", "txt"))
    assert result.record.status == RecordStatus.ARCHIVED
    docx = Document(str(result.files["docx"]))
    assert docx.core_properties.identifier == "BRGY-2024-015"
    assert not [r for p in docx.paragraphs for r in p.runs
                if r.font.highlight_color == WD_COLOR_INDEX.YELLOW]
    assert "Sinuri ni encoder1." in result.files["txt"].read_text(encoding="utf-8")
    assert result.files["docx"].parent.name == "output"

    manifest = json.loads(result.manifest.read_text(encoding="utf-8"))
    assert manifest["originals_verified"] is True
    by_role = {e["role"] for e in manifest["files"]}
    assert {"original", "processed", "output"} <= by_role
    for entry in manifest["files"]:
        path = services.documents.record_path(result.record) / entry["path"]
        assert sha256_file(path) == entry["sha256"]

    assert services.documents.search("Sinuri")[0].record.id == record.id
    assert sha256_file(source) == source_hash
    assert all(ok for _, ok in services.documents.verify_originals(record.id))
    actions = {e.action for e in list_audit(services.db)}
    assert {"import", "ocr_complete", "edit", "submit", "approve", "export",
            "archive"} <= actions


@pytest.mark.ocr
def test_letterhead_logos_are_saved_reviewed_and_exported(real_services, samples_dir,
                                                          tmp_path) -> None:
    services = real_services
    _admin, encoder, _ = make_users(services)
    record = services.documents.import_record(
        encoder, [_copy_sample(samples_dir, tmp_path, "logo_fil_01.png")],
        RecordMetadata(ref_no="BRGY-2024-016", language="eng+fil"))
    assert services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW

    content = services.documents.current_version(record.id).content
    row = content.blocks[0]
    assert [p.align for p in row.pictures] == ["left", "right"]
    assert row.text.splitlines()[0] == "Republika ng Pilipinas"
    folder = services.documents.record_path(record)
    stem = page_stem(services.documents.pages(record.id)[0])
    names = [f"processed/{stem}-picture-1.png", f"processed/{stem}-picture-2.png"]
    assert [p.path for p in row.pictures] == names
    assert all(p.resolve(folder) for p in row.pictures)

    result = services.exports.export(encoder, record.id, ("docx",))
    docx = Document(str(result.files["docx"]))
    assert len(docx.inline_shapes) == 2 and len(docx.tables) == 1
    manifest = json.loads(result.manifest.read_text(encoding="utf-8"))
    assert set(names) <= {e["path"] for e in manifest["files"]}


def _seal_scan(tmp_path: Path) -> Path:
    page = Image.new("L", (2000, 2600), 255)
    draw = ImageDraw.Draw(page)
    draw.ellipse((800, 800, 1130, 1130), outline=0, width=14)
    draw.ellipse((900, 900, 1030, 1030), fill=0)
    path = tmp_path / "scanner-output" / "seal.png"
    path.parent.mkdir(exist_ok=True)
    page.save(path, dpi=(300, 300))
    return path


def test_copy_pictures_setting(fake_services, tmp_path) -> None:
    services = fake_services
    admin, encoder, _ = make_users(services)

    def pictures_after_processing() -> list:
        record = services.documents.import_record(encoder, [_seal_scan(tmp_path)],
                                                  RecordMetadata())
        services.processing.process_record(record.id)
        return services.documents.current_version(record.id).content.pictures()

    (picture,) = pictures_after_processing()
    assert picture.align == "center"
    settings = services.settings.load()
    settings.copy_pictures = False
    services.settings.save(admin, settings)
    assert pictures_after_processing() == []


@pytest.mark.ocr
def test_export_doc_needs_word_or_libreoffice(real_services, samples_dir, tmp_path,
                                              monkeypatch):
    from app.engine.exporters import doc_converter

    monkeypatch.setattr(doc_converter, "find_libreoffice", lambda: None)
    monkeypatch.setattr(doc_converter, "find_word", lambda: None)
    _, encoder, _ = make_users(real_services)
    record = real_services.documents.import_record(
        encoder, [_copy_sample(samples_dir, tmp_path, "clean_eng_01.png")], RecordMetadata())
    real_services.processing.process_record(record.id)
    assert real_services.exports.available_formats()["doc"] is False
    with pytest.raises(ValidationError):
        real_services.exports.export(encoder, record.id, ("docx", "doc"))


# --------------------------------------------------------------------------- crash resume
CRASH_SCRIPT = textwrap.dedent("""
    import sys
    from pathlib import Path
    from app.services.container import open_archive
    services = open_archive(Path(sys.argv[1]))
    services.processing.process_record(int(sys.argv[2]))
    print("finished-without-being-killed")
""")


@pytest.mark.ocr
@pytest.mark.slow
def test_crash_mid_job_then_resume(real_services, samples_dir, tmp_path) -> None:
    services = real_services
    _, encoder, _ = make_users(services)
    source = _multipage_tiff(samples_dir, tmp_path, 4)
    source_hash = sha256_file(source)
    record = services.documents.import_record(encoder, [source], RecordMetadata(ref_no="CRASH"))
    archived = services.documents.abs_path(services.documents.pages(record.id)[0].source_file)
    archived_hash = sha256_file(archived)

    proc = subprocess.Popen([sys.executable, "-c", CRASH_SCRIPT, str(services.archive_root),
                             str(record.id)], cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 120
    try:
        while time.monotonic() < deadline:  # wait until the first page has been stored
            with services.db.read() as conn:
                done = conn.execute("SELECT COUNT(*) FROM ocr_results o JOIN pages p"
                                    " ON p.id = o.page_id WHERE p.record_id = ?",
                                    (record.id,)).fetchone()[0]
            if done >= 1 or proc.poll() is not None:
                break
            time.sleep(0.05)
    finally:
        proc.kill()  # hard kill, like a power cut or Task Manager "End task"
        out, _ = proc.communicate(timeout=30)
    assert "finished-without-being-killed" not in out, "job finished before it could be killed"

    assert services.db.integrity_ok()
    assert services.documents.get_record(record.id).status == RecordStatus.PROCESSING
    assert services.processing.recover_interrupted() == [record.id]
    assert services.documents.get_record(record.id).status == RecordStatus.IMPORTED
    assert services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW
    content = services.documents.current_version(record.id).content
    assert [b.kind for b in content.blocks].count("page_break") == 3
    assert not list(services.archive_root.rglob(f"{TMP_MARKER}*"))
    assert sha256_file(source) == source_hash
    assert sha256_file(archived) == archived_hash
    assert any(e.action == "recover" for e in list_audit(services.db))


# --------------------------------------------------------------------------- job queue
@pytest.mark.ocr
def test_job_manager_runs_in_background_without_blocking(qtbot, real_services, samples_dir,
                                                         tmp_path) -> None:
    from PySide6.QtCore import QTimer

    from app.services.job_manager import JobManager

    services = real_services
    _, encoder, _ = make_users(services)
    ids = [services.documents.import_record(
        encoder, [_copy_sample(samples_dir, tmp_path, name)], RecordMetadata()).id
        for name in ("clean_eng_01.png", "noisy_fil_01.jpg", "table_eng_01.png")]
    manager = JobManager(services.processing, workers=2)
    ticks: list[float] = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start(50)
    finished: list[tuple[int, str]] = []
    manager.job_finished.connect(lambda rid, status: finished.append((rid, status)))
    progress: list[tuple[int, int, int]] = []
    manager.job_progress.connect(lambda *args: progress.append(args))

    assert manager.enqueue(ids) == 3
    assert manager.enqueue(ids) == 0  # duplicates ignored while queued
    qtbot.waitUntil(lambda: len(finished) == 3, timeout=180_000)
    timer.stop()

    assert sorted(finished) == sorted((i, "needs_review") for i in ids)
    assert not manager.is_busy()
    assert any(p[1] == p[2] == 1 for p in progress)
    gaps = [b - a for a, b in itertools.pairwise(ticks)]
    assert len(ticks) > 20 and max(gaps) < 1.0, "GUI thread was blocked during OCR"


def test_search_shows_the_best_hits_first_with_their_text(fake_services, tmp_path) -> None:
    services = fake_services
    _admin, encoder, _reviewer = make_users(services)
    Image.new("L", (200, 200), 255).save(tmp_path / "s.png")
    for title in ("Budget", "Ordinance", "Ordinance on the ordinance", "Minutes"):
        services.documents.import_record(encoder, [tmp_path / "s.png"],
                                         RecordMetadata(title=title))
    hits = services.documents.search("ordin")
    assert [h.record.title for h in hits] in (
        ["Ordinance", "Ordinance on the ordinance"], ["Ordinance on the ordinance", "Ordinance"])
    assert [h.rank for h in hits] == sorted(h.rank for h in hits)
    assert services.documents.search("ordin", limit=1)[0].record.id == hits[0].record.id
    assert hits[0].record.page_count == 1
    assert services.documents.search("nowhere") == []
