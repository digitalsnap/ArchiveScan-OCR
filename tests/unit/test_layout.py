"""Layout rebuild, ruled-table detection and the editable document model."""

from __future__ import annotations

from pathlib import Path

from app.engine import imageio
from app.engine.document import Block, EditableDocument, Run, document_from_layout
from app.engine.layout import (
    Paragraph,
    TableBlock,
    build_page_layout,
    order_blocks,
    order_cell_words,
)
from app.engine.ocr.base import OcrWord
from app.engine.preprocess import to_gray
from app.engine.tables import detect_tables


def w(text: str, left: int, top: int, height: int = 40, conf: float = 95.0, *,
      block: int = 1, par: int = 1, line: int = 1) -> OcrWord:
    return OcrWord(text, left, top, 20 * len(text), height, conf, block, par, line, 0)


def test_heading_level_follows_size_ratio() -> None:
    body = [w("body", 200, 400 + 60 * i, block=2, par=1, line=i + 1) for i in range(3)]
    big = build_page_layout([w("TITLE", 900, 100, height=72), *body], 2480, 1000)
    medium = build_page_layout([w("TITLE", 900, 100, height=54), *body], 2480, 1000)
    same = build_page_layout([w("TITLE", 900, 100, height=42), *body], 2480, 1000)
    assert (big.blocks[0].kind, big.blocks[0].level) == ("heading", 1)
    assert (medium.blocks[0].kind, medium.blocks[0].level) == ("heading", 2)
    assert same.blocks[0].kind == "paragraph"


def test_words_become_lines_paragraphs_and_heading() -> None:
    words = [
        w("CERTIFICATION", 900, 100, height=56, block=1, par=1, line=1),
        w("This", 200, 300, block=2, par=1, line=1), w("is", 300, 300, block=2, par=1, line=1),
        w("to", 360, 300, block=2, par=1, line=1),
        w("certify", 200, 360, block=2, par=1, line=2), w("that", 380, 360, block=2, par=1, line=2),
        w("Issued", 200, 600, block=3, par=1, line=1), w("today", 360, 600, block=3, par=1, line=1),
    ]
    layout = build_page_layout(words, 2480, 1000)
    kinds = [(b.kind, b.text) for b in layout.blocks if isinstance(b, Paragraph)]
    assert kinds == [("heading", "CERTIFICATION"), ("paragraph", "This is to certify that"),
                     ("paragraph", "Issued today")]
    assert layout.blocks[0].level == 2


def test_large_vertical_gap_splits_a_paragraph() -> None:
    words = [w("one", 200, 100, line=1), w("two", 200, 150, line=2), w("three", 200, 600, line=3)]
    layout = build_page_layout(words, 2480, 1000)
    assert [b.text for b in layout.blocks] == ["one two", "three"]


def test_single_column_reads_top_to_bottom_even_if_tesseract_did_not() -> None:
    words = [w("later", 200, 800, block=1), w("first", 200, 100, block=2)]
    layout = build_page_layout(words, 2480, 1000)
    assert [b.text for b in layout.blocks] == ["first", "later"]


def test_two_columns_keep_tesseract_column_order() -> None:
    left = [w("L1", 200, 100, block=1, line=1), w("L2", 200, 400, block=1, par=2, line=2)]
    right = [w("R1", 1400, 100, block=2, line=1)]
    layout = build_page_layout(left + right, 2480, 1000)
    assert [b.text for b in layout.blocks] == ["L1", "L2", "R1"]
    assert order_blocks(layout.blocks) == layout.blocks


def test_letterhead_and_signature_keep_line_breaks_but_prose_reflows() -> None:
    letterhead = [w("Republic", 950, 100, line=1), w("Province", 900, 150, line=2),
                  w("MUNICIPALITY", 820, 200, line=3)]
    prose = [w("x" * 60, 200, 400, block=2, line=1), w("y" * 60, 200, 450, block=2, line=2),
             w("end", 200, 500, block=2, line=3)]
    signature = [w("MARIA", 1700, 800, block=3, line=1), w("Registrar", 1700, 850, block=3, line=2)]
    layout = build_page_layout(letterhead + prose + signature, 2480, 1000)
    flags = [(b.text.split()[0], b.keep_lines) for b in layout.blocks]
    assert flags == [("Republic", True), ("x" * 60, False), ("MARIA", True)]
    doc = document_from_layout([layout], 70)
    assert doc.blocks[0].text == "Republic\nProvince\nMUNICIPALITY"
    assert "\n" not in doc.blocks[1].text
    assert doc.blocks[2].text == "MARIA\nRegistrar"


def test_cell_words_are_ordered_by_line_then_x() -> None:
    items = list(enumerate([w("Reyes", 400, 102, height=38), w("Eduardo", 100, 100, height=40),
                            w("M.", 300, 104, height=36), w("Jr.", 100, 160)]))
    ordered = [word.text for _, word in order_cell_words(items)]
    assert ordered == ["Eduardo", "M.", "Reyes", "Jr."]


def test_ruled_table_is_detected_with_rows_and_columns(samples_dir: Path) -> None:
    gray = to_gray(imageio.load_pages(samples_dir / "table_eng_01.png")[0].image)
    tables = detect_tables(gray)
    assert len(tables) == 1
    assert (tables[0].rows, tables[0].cols) == (6, 4)


def test_plain_page_has_no_table(samples_dir: Path) -> None:
    gray = to_gray(imageio.load_pages(samples_dir / "clean_eng_01.png")[0].image)
    assert detect_tables(gray) == []


def test_words_inside_table_go_to_cells(samples_dir: Path) -> None:
    gray = to_gray(imageio.load_pages(samples_dir / "table_eng_01.png")[0].image)
    table = detect_tables(gray)[0]
    x = (table.col_edges[1] + table.col_edges[2]) // 2
    y = (table.row_edges[0] + table.row_edges[1]) // 2
    inside = OcrWord("Name", x - 40, y - 20, 80, 40, 96)
    outside = OcrWord("Footer", 200, table.top + table.height + 300, 120, 40, 96)
    layout = build_page_layout([inside, outside], gray.shape[1], gray.shape[0], tables=[table])
    tables = [b for b in layout.blocks if isinstance(b, TableBlock)]
    assert tables[0].rows_text()[0][1] == "Name"
    assert [b.text for b in layout.blocks if isinstance(b, Paragraph)] == ["Footer"]


def test_document_from_layout_keeps_refs_and_weak_flags() -> None:
    words = [w("Good", 200, 100, conf=96), w("w0rd", 320, 100, conf=41)]
    doc = document_from_layout([build_page_layout(words, 2480, 1000, page_index=0),
                                build_page_layout(words, 2480, 1000, page_index=1)], 70)
    kinds = [b.kind for b in doc.blocks]
    assert kinds == ["paragraph", "page_break", "paragraph"]
    runs = doc.blocks[0].runs
    assert [(r.text, r.ref, r.weak) for r in runs] == [
        ("Good", "0:0", False), (" ", None, False), ("w0rd", "0:1", True)]
    assert doc.blocks[2].runs[0].ref == "1:0"
    assert doc.weak_count() == 2
    assert "--- Page 2 ---" in doc.plain_text()


def test_document_json_round_trip_and_clear_weak() -> None:
    doc = EditableDocument([
        Block("heading", [Run("KATIBAYAN", "0:0", False)], level=1),
        Block("paragraph", [Run("Ito ay ", None), Run("nagpapatunay", "0:2", True)]),
        Block("table", rows=[["Blg.", "Pangalan"], ["1", "Maria Santos"]]),
    ])
    again = EditableDocument.from_json(doc.to_json())
    assert again == doc
    assert again.plain_text() == ("KATIBAYAN\n\nIto ay nagpapatunay\n\n"
                                  "Blg.\tPangalan\n1\tMaria Santos")
    again.clear_weak()
    assert again.weak_count() == 0
