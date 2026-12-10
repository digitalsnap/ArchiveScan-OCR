"""Tesseract adapter, end-to-end pipeline and the command-line tool."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document

from app.engine import imageio
from app.engine.ocr.base import EngineUnavailableError
from app.engine.pipeline import PipelineOptions, build_document, process_file

pytestmark = pytest.mark.ocr
ROOT = Path(__file__).resolve().parents[2]


def test_engine_reports_version_and_languages(engine) -> None:
    assert engine.version().startswith("tesseract 5")
    assert {"eng", "fil", "ceb"} <= set(engine.available_languages())
    assert "osd" not in engine.available_languages()


def test_recognize_returns_words_with_boxes(engine, samples_dir: Path) -> None:
    page = imageio.load_pages(samples_dir / "clean_eng_01.png")[0]
    words = engine.recognize(page.image, "eng", dpi=300)
    texts = [w.text for w in words]
    assert "Republic" in texts and "Philippines" in texts
    h, wdt = page.image.shape[:2]
    for word in words:
        assert 0 <= word.left < wdt and 0 <= word.top < h
        assert word.width > 0 and word.height > 0
        assert 0 <= word.conf <= 100
        assert word.block > 0 and word.line > 0


def test_missing_language_is_reported(engine, samples_dir: Path) -> None:
    page = imageio.load_pages(samples_dir / "clean_eng_01.png")[0]
    assert engine.check_languages("eng+xyz") == ["xyz"]
    with pytest.raises(EngineUnavailableError):
        engine.recognize(page.image, "eng+xyz")


def test_pipeline_on_multipage_pdf(engine, samples_dir: Path, tmp_path: Path) -> None:
    from PIL import Image

    first = Image.open(samples_dir / "clean_fil_01.png").convert("RGB")
    second = Image.open(samples_dir / "clean_eng_02.png").convert("RGB")
    pdf = tmp_path / "two.pdf"
    first.save(pdf, save_all=True, append_images=[second], resolution=300)
    seen: list[tuple[int, int]] = []
    results = process_file(pdf, engine, PipelineOptions(),
                           progress=lambda i, n: seen.append((i, n)))
    assert len(results) == 2 and seen[-1] == (2, 2)
    doc = build_document(results, 70)
    assert [b.kind for b in doc.blocks].count("page_break") == 1
    text = doc.plain_text()
    assert "KATIBAYAN" in text and "MEMORANDUM" in text
    headings = [b.text for b in doc.blocks if b.kind == "heading"]
    assert any("KATIBAYAN" in h for h in headings)


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "app.engine.pipeline", *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=300, check=False)


def test_cli_writes_docx_and_txt(engine, samples_dir: Path, tmp_path: Path) -> None:
    out, txt = tmp_path / "out.docx", tmp_path / "out.txt"
    result = _cli(str(samples_dir / "rotated_fil_01.png"), "--lang", "eng+fil",
                  "--out", str(out), "--txt", str(txt))
    assert result.returncode == 0, result.stderr
    assert "1 page(s)" in result.stdout
    body = "\n".join(p.text for p in Document(str(out)).paragraphs)
    assert "Republika ng Pilipinas" in body
    assert "Republika ng Pilipinas" in txt.read_text(encoding="utf-8")


def test_cli_writes_a_mirror_copy_as_word_and_pdf(engine, samples_dir: Path,
                                                   tmp_path: Path) -> None:
    import pypdfium2 as pdfium

    out, pdf = tmp_path / "mirror.docx", tmp_path / "mirror.pdf"
    result = _cli(str(samples_dir / "clean_eng_01.png"), "--mirror", "--out", str(out),
                  "--pdf", str(pdf))
    assert result.returncode == 0, result.stderr
    assert out.is_file()
    text = pdfium.PdfDocument(pdf.read_bytes())[0].get_textpage().get_text_range()
    assert "official copy" in text
    alone = _cli(str(samples_dir / "clean_eng_01.png"), "--pdf", str(tmp_path / "x.pdf"))
    assert alone.returncode == 2 and "--mirror" in alone.stderr


def test_cli_writes_an_archive_pdf(engine, samples_dir: Path, tmp_path: Path) -> None:
    import pypdfium2 as pdfium

    sample = samples_dir / "clean_eng_01.png"
    archive = tmp_path / "archive.pdf"
    result = _cli(str(sample), "--out", str(tmp_path / "a.docx"), "--pdfa", str(archive))
    assert result.returncode == 0, result.stderr
    pdf = pdfium.PdfDocument(archive.read_bytes())
    assert pdf[0].get_textpage().get_text_range().strip()
    assert bytes(pdf.get_attachment(0).get_data()) == sample.read_bytes()


def test_cli_errors_are_plain(engine, samples_dir: Path, tmp_path: Path) -> None:
    missing = _cli(str(tmp_path / "nope.png"))
    assert missing.returncode == 2 and "not found" in missing.stderr
    bad_lang = _cli(str(samples_dir / "clean_eng_01.png"), "--lang", "xyz",
                    "--out", str(tmp_path / "x.docx"))
    assert bad_lang.returncode == 3 and "xyz" in bad_lang.stderr
