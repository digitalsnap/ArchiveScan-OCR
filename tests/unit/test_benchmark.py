"""The private accuracy comparison tool, on a synthetic archive."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.services.document_service import RecordMetadata
from tests.conftest import make_users
from tests.fakes import FakeEngine
from tests.form_photo import font
from tools import benchmark


def _approved(services, users, tmp_path: Path, ref: str) -> int:
    _, encoder, reviewer = users
    scan = tmp_path / "in" / f"{ref}.png"
    scan.parent.mkdir(exist_ok=True)
    image = Image.new("L", (1400, 400), 255)
    ImageDraw.Draw(image).text((40, 40), "scan", fill=0, font=font(40))
    image.save(scan, dpi=(300, 300))
    record = services.documents.import_record(encoder, [scan], RecordMetadata(ref_no=ref))
    services.processing.process_record(record.id)
    services.documents.submit_for_review(encoder, record.id)
    services.documents.approve(reviewer, record.id)
    return record.id


def test_prepare_read_and_score(fake_services, tmp_path) -> None:
    services = fake_services
    users = make_users(services)
    for ref in ("BM-001", "BM-002"):
        _approved(services, users, tmp_path, ref)
    out = tmp_path / "private" / "bench"
    counts = benchmark.prepare(services.archive_root, out, limit=5)
    assert counts == {"records": 2, "pages": 2}
    assert sorted(p.name for p in (out / "scans").iterdir()) == ["BM-001", "BM-002"]
    truth = (out / "truth" / "BM-001.txt").read_text(encoding="utf-8")
    assert "Republic of the Philippines" in truth
    assert (out / "archivescan_first" / "BM-001.txt").is_file()
    assert "abbyy" in (out / "INSTRUCTIONS.txt").read_text(encoding="utf-8")

    assert benchmark.read(out, engine_factory=FakeEngine) == 2
    (out / "abbyy" / "BM-001.txt").write_text("Republic of the Philipines Katibayan",
                                              encoding="utf-8")
    sets = {s.name: s for s in benchmark.score(out)}
    assert sets["archivescan_first"].cer == 0 and sets["archivescan_first"].records == 2
    assert sets["archivescan_today"].records == 2
    assert sets["abbyy"].records == 1 and 0 < sets["abbyy"].cer < 0.1
    assert sets["abbyy"].recall == pytest.approx(0.8)
    report = (out / "report.txt").read_text(encoding="utf-8")
    assert "leans" in report or "lean" in report
    assert "Republic" not in report  # numbers only
    assert "BM-001" in (out / "report.csv").read_text(encoding="utf-8")


def test_the_copies_never_go_into_the_repository(fake_services) -> None:
    with pytest.raises(benchmark.BenchmarkError):
        benchmark.prepare(fake_services.archive_root, benchmark.ROOT / "tests" / "_output" / "b")
    with pytest.raises(benchmark.BenchmarkError):
        benchmark.prepare(fake_services.archive_root, fake_services.archive_root / "bench")
    assert benchmark.main(["prepare", "--archive", str(fake_services.archive_root), "--out",
                           str(benchmark.ROOT / "x")]) == 2


def test_word_recall_ignores_order() -> None:
    assert benchmark.word_recall("a b c d", "d c b a") == 1.0
    assert benchmark.word_recall("a a b", "a b") == pytest.approx(2 / 3)
