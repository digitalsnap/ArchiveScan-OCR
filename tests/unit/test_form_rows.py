"""Form pages mirrored: rows with tab stops, dark heading bars, sizes and their Word file."""

from __future__ import annotations

import pytest
from docx import Document
from docx.enum.text import WD_LINE_SPACING, WD_TAB_LEADER
from docx.oxml.ns import qn
from docx.shared import Pt

from app.engine.document import SCHEMA, Block, EditableDocument, Run, document_from_layout
from app.engine.exporters.docx_exporter import BAR_FILL, DocxMetadata, export_docx
from app.engine.forms import form_rows
from app.engine.geometry import (
    TAB_ROOM,
    WORD_LINE,
    PageSetup,
    block_spacing,
    page_setup,
)
from app.engine.layout import (
    FormMarks,
    FormRow,
    PageLayout,
    TabStop,
    build_form_rows,
    build_page_layout,
)
from app.engine.ocr.base import OcrWord


def _word(text: str, left: int, top: int, height: int = 30, conf: float = 95.0) -> OcrWord:
    return OcrWord(text, left, top, 20 * len(text), height, conf)


def _rows(words: list[OcrWord], marks: FormMarks) -> list[FormRow]:
    words = form_rows(words)  # numbered row by row, as the pipeline does
    return build_form_rows(words, list(range(len(words))), marks)


def _shape(row: FormRow) -> list:
    """Labels as text, tab stops as (x, dotted)."""
    return [(item.x, item.leader) if isinstance(item, TabStop)
            else " ".join(w.text for _, w in item) for item in row.items]


def test_labels_and_fill_in_lines_become_tab_stops() -> None:
    words = [_word("GIVEN", 100, 100), _word("NAME", 220, 100), _word("SURNAME", 1000, 100),
             _word("7.", 40, 300)]
    lines = [(330, 125, 650, 4), (1160, 125, 740, 4),      # under row 1, at its baseline
             (100, 200, 500, 4), (700, 206, 1200, 4),      # a blank row in two columns
             # a blank row on a tilted photo: it drifts down into the next row's height
             (0, 270, 130, 4), (180, 280, 920, 4), (1150, 300, 750, 4)]
    rows = _rows(words, FormMarks(lines, []))
    assert [_shape(r) for r in rows] == [
        ["GIVEN NAME", (1000, True), "SURNAME", (1900, True)],
        [(600, True), (700, False), (1900, True)],      # the gap between columns stays blank
        [(130, True), (180, False), (1100, True), (1150, False), (1900, True)],
        ["7."],  # a fill-in line is written on: one above a label is not its line
    ]
    assert rows[1].box[0] == 100 and not rows[1].words


def test_text_after_a_bar_or_past_the_end_of_a_line_starts_at_its_own_place() -> None:
    words = [_word("POSITION", 300, 100), _word("PHOTO", 1500, 100),
             _word("EDUCATION", 100, 300, height=50), _word("(BEGIN", 290, 310)]
    lines = [(480, 125, 700, 4)]  # stops at the box around the word PHOTO
    rows = _rows(words, FormMarks(lines, [(90, 295, 195, 60)]))
    assert [_shape(r) for r in rows] == [
        ["POSITION", (1180, True), (1500, False), "PHOTO"],
        ["EDUCATION", (290, False), "(BEGIN"],  # the bar's font may be wider than printed
    ]


def test_words_on_dark_bars_share_one_size_and_a_title_keeps_its_own() -> None:
    words = [_word("BIO-DATA", 100, 40, height=110),
             *[_word(label, 100, 300 + 100 * n) for n, label in enumerate(("NAME", "AGE",
                                                                              "SEX", "TIN"))],
             _word("EDUCATION", 100, 700, height=50), _word("SCHOOL", 900, 710),
             _word("EMPLOYMENT", 100, 800, height=46), _word("(BEGIN", 700, 810)]
    bars = [(90, 30, 300, 130), (90, 695, 260, 60), (90, 795, 300, 56)]  # the white words
    rows = {r.words[0][1].text: r for r in _rows(words, FormMarks([], bars)) if r.words}
    title, education, employment = rows["BIO-DATA"], rows["EDUCATION"], rows["EMPLOYMENT"]
    assert (title.kind, title.level, title.bar_height, title.text_height) == ("heading", 1,
                                                                               110, 110)
    # section bars: one size for all (OCR boxes on a bar vary), the labels beside them stay
    assert education.bar_height == employment.bar_height == 50
    assert education.text_height == employment.text_height == 30
    assert _shape(education) == ["EDUCATION", (900, False), "SCHOOL"]
    texts = {r.words[0][1].text: [w.text for i, w in r.words if i in r.bar_words]
             for r in rows.values()}
    assert texts["EMPLOYMENT"] == ["EMPLOYMENT"]  # "(BEGIN" beside the bar is not on it


def _row(top: int, left: int = 300, height: int = 40, text: str = "LABEL") -> FormRow:
    word = _word(text, left, top, height=height)
    return FormRow([[(0, word)], TabStop(1500, True)],
                   (left, top, 1500, top + height), text_height=height)


def test_rows_get_measured_size_tabs_and_space_from_baseline_to_baseline() -> None:
    blank = FormRow([TabStop(1500, True)], (300, 336, 1500, 344), text_height=40)
    rows = [_row(100), _row(200), blank, _row(345), _row(445)]  # baselines 140, 240, 340...
    layout = PageLayout(0, 2550, 3300, rows, dpi=300)
    spacing = block_spacing(layout)
    size = spacing[0].font_size
    assert size and 10 <= size <= 14              # 40 px letters at 300 dpi
    assert spacing[2].font_size == size           # a blank row is as tall as the labels
    assert spacing[0].tabs == [(288.0, True)]     # 1200 px from the margin
    # 100 px (24 pt) from baseline to baseline (a blank row's: its line); Word's line takes
    # 1.2 x the size of that
    usual = 24 - WORD_LINE * size
    assert spacing[1].space_before == pytest.approx(usual, abs=0.25)
    assert spacing[2].space_before == pytest.approx(usual, abs=0.25)
    # 45 px (10.8 pt) is closer than Word can set two lines: no space, and the next row
    # makes up for it, so the rows after it stay where they are printed
    assert spacing[3].space_before == 0.0
    assert spacing[4].space_before < usual - 3
    total = sum(s.space_before for s in spacing[1:]) + WORD_LINE * size * 4
    assert total == pytest.approx((485 - 140) / 300 * 72, abs=0.5)


def test_rows_wider_than_the_paper_are_squeezed_in_keeping_their_columns() -> None:
    # a photo to the edge of the paper: fill-in lines run the whole width of the picture
    rows = [FormRow([[(0, _word("NAME", 0, 100 * n))], TabStop(1275, True),
                     [(1, _word("SEX", 1275, 100 * n))], TabStop(2550, True)],
                    (0, 100 * n, 2550, 100 * n + 30), text_height=30) for n in range(1, 4)]
    layout = PageLayout(0, 2550, 3300, rows, dpi=300)
    setup = page_setup(layout)
    room = (setup.width - setup.left - setup.right) * 72 - TAB_ROOM
    spacing = block_spacing(layout)
    for s in spacing:
        middle, end = (position for position, _ in s.tabs)
        assert end <= room + 0.5
        assert middle == pytest.approx(end / 2, abs=0.5)  # still the middle of the row
    assert spacing[0].font_size < 9  # 30 px letters (7 pt) a little smaller, as the rest


def test_form_rows_and_bars_survive_saving() -> None:
    row = Block("paragraph", [Run("EDUCATION", "0:1", bar=True), Run("\t"), Run("SCHOOL", "0:2"),
                              Run("\t")],
                tabs=[(120.5, False), (560.0, True)], font_size=8.5, bar_size=16.0)
    doc = EditableDocument([row, Block("paragraph", [Run("\t")], tabs=[(560.0, True)],
                                       font_size=8.5)])
    again = EditableDocument.from_json(doc.to_json())
    assert again == doc and doc.to_dict()["schema"] == SCHEMA
    assert again.blocks[0].size_of(again.blocks[0].runs[0]) == 16.0
    assert again.blocks[0].size_of(again.blocks[0].runs[2]) == 8.5
    # saved before form rows (schema 4): no tabs, sizes or bars
    old = EditableDocument.from_dict({"schema": 4, "blocks": [
        {"kind": "paragraph", "runs": [{"text": "Hello", "ref": "0:0", "weak": False,
                                        "ai_from": None}]}]})
    block = old.blocks[0]
    assert (block.tabs, block.font_size, block.bar_size, block.runs[0].bar) == ([], None, None,
                                                                                 False)


def test_word_gets_dotted_tab_stops_white_bars_and_measured_lines(tmp_path) -> None:
    doc = EditableDocument([
        Block("paragraph", [Run("EDUCATION", "0:1", bar=True), Run("\t"), Run("SCHOOL", "0:2"),
                            Run("\t")],
              tabs=[(120.5, False), (900.0, True)], font_size=8.5, bar_size=16.0,
              space_before=6.0),
        Block("paragraph", [Run("\t")], tabs=[(560.0, True)], font_size=8.5, space_before=4.0),
    ], [PageSetup(8.5, 14.0, 0.4, 0.4, 0.3, 0.3)])
    path = export_docx(doc, tmp_path / "form.docx", DocxMetadata(title="Form"))
    first, blank = Document(str(path)).paragraphs[:2]
    stops = list(first.paragraph_format.tab_stops)
    # the second stop is past the paper's text width: kept just inside the margin
    assert [s.position.pt for s in stops] == pytest.approx([120.5, 7.9 * 72 - TAB_ROOM])
    assert [s.leader for s in stops] == [WD_TAB_LEADER.SPACES, WD_TAB_LEADER.DOTS]
    bar, rest = first.runs
    assert (bar.text, bar.font.bold, str(bar.font.color.rgb), bar.font.size) == (
        "EDUCATION", True, "FFFFFF", Pt(16))
    assert bar._r.rPr.find(qn("w:shd")).get(qn("w:fill")) == BAR_FILL
    assert (rest.text, rest.font.size, rest.font.bold) == ("\tSCHOOL\t", Pt(8.5), None)
    # the line as tall as its largest letters need, the paragraph mark sized too
    fmt = first.paragraph_format
    assert (fmt.line_spacing_rule, fmt.line_spacing, fmt.space_after) == (
        WD_LINE_SPACING.AT_LEAST, Pt(WORD_LINE * 16), Pt(0))
    mark = blank._p.pPr.find(qn("w:rPr")).find(qn("w:sz"))
    assert mark.get(qn("w:val")) == "17"
    assert blank.text == "\t"
    assert [s.leader for s in blank.paragraph_format.tab_stops] == [WD_TAB_LEADER.DOTS]


def test_a_form_page_is_laid_out_in_rows() -> None:
    words = form_rows([_word("NAME", 100, 100), _word("AGE", 100, 200)])
    layout = build_page_layout(words, 2550, 3300, form=FormMarks([(190, 125, 900, 4)], []))
    assert all(isinstance(b, FormRow) for b in layout.blocks)
    doc = document_from_layout([layout], 70)
    assert [b.text for b in doc.blocks] == ["NAME\t", "AGE"]
    assert doc.blocks[0].tabs and doc.blocks[0].tabs[0][1] is True
