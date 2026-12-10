"""Words taken from a PDF page's own text, and the page rendered without them."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pytest

from app.engine import imageio, pdftext
from app.engine.ocr.base import OcrWord
from app.engine.pdftext import ENGINE_LABEL, read_page, render_without_text
from app.engine.pipeline import PipelineOptions, process_page
from tests.bill_page import PAGE, Picture, Rect, Text, bill_parts, texts, write_bill_pdf
from tests.fakes import FakeEngine

DPI = 300
PX = DPI / 72


@pytest.fixture(scope="module")
def bill_pdf(tmp_path_factory) -> Path:
    return write_bill_pdf(tmp_path_factory.mktemp("bill") / "bill.pdf")


@pytest.fixture(scope="module")
def read(bill_pdf: Path) -> tuple[np.ndarray, list[OcrWord]]:
    image, words = read_page(bill_pdf, 0, DPI)
    assert words is not None
    return image, words


def test_the_words_are_exactly_the_files_own(read) -> None:
    _, words = read
    assert Counter(w.text for w in words) == Counter(
        word for line in texts() for word in line.text.split())
    assert all(w.conf == 100.0 for w in words)


def test_each_line_keeps_its_place_size_weight_and_colour(read) -> None:
    _, words = read
    for line in texts():
        first = line.text.split()[0]
        word = min((w for w in words if w.text == first),
                   key=lambda w: abs(w.baseline - line.baseline * PX)
                   + abs(w.left - line.x * PX))
        # within a pixel: pdfium stretches the page to whole pixels (3300.0 -> 3301 rows)
        assert abs(word.baseline - line.baseline * PX) < 1.0, line
        assert abs(word.left - line.x * PX) < 0.3 * line.size * PX, line
        assert word.size == line.size
        assert word.weight == (700 if line.bold else 400)
        assert word.color == "{:02X}{:02X}{:02X}".format(*line.color)
        assert word.font.startswith("Helvetica")


def test_words_on_one_line_share_a_line_and_wide_gaps_split_it(read) -> None:
    _, words = read
    lines: dict[tuple[int, int], list[str]] = {}
    for w in words:
        lines.setdefault((w.block, w.line), []).append(w.text)
    joined = {" ".join(v) for v in lines.values()}
    assert "Ms. Maria Santos Reyes" in joined
    assert "Monthly Recurring Fee (MRF)" in joined   # the amount far to its right is apart
    assert "Php 1,250.00" in joined
    address = next(k for k, v in lines.items() if v[0] == "21")
    assert [" ".join(lines[(address[0], n)]) for n in range(1, 6)] == [
        "21 Lot 9 Block 3 Phase 2", "Mabini Subd Rizal Street", "Barangay 12-B",
        "Sample City, Province", "1000"]  # one block, line by line


def test_turned_text_is_not_taken_as_words(read) -> None:
    _, words = read
    assert not [w for w in words if "746000001" in w.text]


def test_the_word_boxes_cover_the_text_ink(read, bill_pdf: Path) -> None:
    image, words = read
    without = render_without_text(bill_pdf, 0, DPI)
    changed = np.abs(image.astype(int) - without.astype(int)).sum(axis=2) > 60
    inside = np.zeros_like(changed)
    for w in words:
        inside[w.top - 2:w.bottom + 2, w.left - 2:w.right + 2] = True
    assert changed.sum() > 10_000
    assert not (changed & ~inside).any()
    assert all(changed[w.top:w.bottom, w.left:w.right].any() for w in words)


def test_the_page_without_text_keeps_pictures_boxes_and_turned_text(tmp_path: Path,
                                                                    bill_pdf: Path) -> None:
    before = hashlib.sha256(bill_pdf.read_bytes()).hexdigest()
    without = render_without_text(bill_pdf, 0, DPI)
    assert hashlib.sha256(bill_pdf.read_bytes()).hexdigest() == before  # never written
    parts = [p for p in bill_parts() if not isinstance(p, Text) or p.turned]
    expected = pdfium.PdfDocument(str(write_bill_pdf(tmp_path / "no-text.pdf", parts)))
    plain = imageio.to_array(expected[0].render(scale=PX).to_pil())
    expected.close()
    assert without.shape == plain.shape
    assert np.abs(without.astype(int) - plain.astype(int)).max() <= 2


def test_a_scanners_invisible_ocr_layer_is_read_by_ocr(tmp_path: Path) -> None:
    path = write_bill_pdf(tmp_path / "scan.pdf", invisible=True)
    _, words = read_page(path, 0, 100)
    assert words is None


def test_a_scan_with_a_little_text_added_is_read_by_ocr(tmp_path: Path) -> None:
    scan = np.full((330, 255, 3), 250, np.uint8)
    parts = [Picture(0, 0, PAGE[0], PAGE[1], scan),
             Text("Received: 2024-01-05 by the records office", 40, 40, 9)]
    _, words = read_page(write_bill_pdf(tmp_path / "stamped.pdf", parts), 0, 100)
    assert words is None
    _, words = read_page(write_bill_pdf(tmp_path / "short.pdf", [Text("Page 2", 40, 40, 9)]),
                         0, 100)
    assert words is None  # too little text to be a page of text


def test_characters_without_letters_send_the_page_to_ocr(tmp_path: Path,
                                                         monkeypatch) -> None:
    """A font without a Unicode table gives characters pdfium cannot name (here every "x")."""
    parts = [Text("Mixed text with x marks: x x x x", 40, 40 + 12 * i, 9) for i in range(8)]
    parts.append(Rect(10, 10, 20, 20, fill=(0, 0, 0)))
    path = write_bill_pdf(tmp_path / "unmapped.pdf", parts)
    assert read_page(path, 0, 100)[1] is not None
    monkeypatch.setattr(pdftext, "_unreadable", lambda raw, page, index, char: char == "x")
    assert read_page(path, 0, 100)[1] is None


def test_a_pdf_page_with_text_skips_ocr_in_the_pipeline(bill_pdf: Path) -> None:
    page = imageio.load_page(bill_pdf, 0)
    assert page.words is not None
    engine = FakeEngine()
    result = process_page(page, engine, PipelineOptions(languages="eng"))
    assert engine.calls == 0
    assert any(step.startswith("pdf-text:") for step in result.steps)
    assert result.ocr.engine == ENGINE_LABEL
    assert result.ocr.words and all(w.conf == 100.0 for w in result.ocr.words)
    assert result.display_image.shape[:2] == page.image.shape[:2]  # geometry kept


def test_style_fields_are_stored_only_when_set() -> None:
    read_word = OcrWord("Total", 10, 20, 30, 12, 91.0)
    assert set(read_word.to_dict()).isdisjoint({"font", "size", "weight", "color",
                                                "baseline"})
    pdf_word = OcrWord("Total", 10, 20, 30, 12, 100.0, font="Helvetica-Bold", size=8.0,
                       weight=700, color="232323", baseline=31.5)
    assert OcrWord.from_dict(pdf_word.to_dict()) == pdf_word
    assert OcrWord.from_dict(read_word.to_dict()) == read_word
