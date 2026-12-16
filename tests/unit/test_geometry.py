"""Paper size, margins and spacing measured on the scan, and how the document keeps them."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.engine.document import Block, EditableDocument, Run, document_from_layout
from app.engine.geometry import (
    BlockSpacing,
    PageSetup,
    block_spacing,
    page_setup,
    paper_size,
)
from app.engine.layout import build_page_layout, column_blocks
from app.engine.ocr.base import OcrWord
from app.engine.tables import TableRegion

A4_PX = (2480, 3508)  # A4 at 300 dpi


def w(text: str, left: int, top: int, height: int = 40, conf: float = 95.0, *,
      block: int = 1, par: int = 1, line: int = 1, width: int | None = None) -> OcrWord:
    return OcrWord(text, left, top, width or 20 * len(text), height, conf, block, par, line, 0)


def _letter_page() -> list[OcrWord]:
    """A certification: centred title, justified prose with an indented first line, and a
    signature block on the right. Text runs from x=300 to x=2180 (1 inch margins)."""
    title = [w("CERTIFICATION", 1110, 300, height=72, block=1)]
    prose = [w("x", 450, 500, block=2, line=1, width=1720),   # first line indented 0.5 in
             w("x", 300, 560, block=2, line=2, width=1880),
             w("x", 300, 620, block=2, line=3, width=1880),
             w("end", 300, 680, block=2, line=4)]
    signature = [w("MARIA", 1700, 1000, block=3, line=1),
                 w("Registrar", 1700, 1060, block=3, line=2)]
    return title + prose + signature


@pytest.mark.parametrize(("size", "paper"), [
    ((8.27, 11.69), (8.27, 11.69)),   # A4
    ((8.4, 10.9), (8.5, 11.0)),       # Letter, slightly off
    ((8.5, 13.0), (8.5, 13.0)),       # Folio ("long")
    ((11.69, 8.27), (11.69, 8.27)),   # A4 landscape
    ((8.27, 6.2), (8.27, 11.69)),     # top half of an A4 page
    ((8.5, 5.0), (8.5, 11.0)),        # top of a Letter-width page: the shortest such paper
    ((5.0, 7.0), (5.0, 7.0)),         # no standard paper: the scan's own size
])
def test_paper_size_snaps_to_standard_paper(size, paper) -> None:
    assert paper_size(*size) == paper


def test_paper_is_found_although_straightening_made_the_page_larger() -> None:
    wide, tall = A4_PX
    grown = (180, 130)  # px: what a turn of 3 degrees adds
    moved = [replace(word, left=word.left + 90, top=word.top + 65) for word in _letter_page()]
    layout = build_page_layout(moved, wide + grown[0], tall + grown[1], grown=grown)
    assert page_setup(layout) == PageSetup(width=8.27, height=11.69, top=1.0, bottom=1.0,
                                           left=1.0, right=1.0)
    # cut at the sheet afterwards (dark scanner edges), nothing of it is left
    assert page_setup(build_page_layout(_letter_page(), wide, tall)).width == 8.27


def test_page_setup_measures_paper_and_margins() -> None:
    layout = build_page_layout(_letter_page(), *A4_PX)
    setup = page_setup(layout)
    # right margin 8.27 - 2180/300 = 1.003 in: evened with the left one
    assert setup == PageSetup(width=8.27, height=11.69, top=1.0, bottom=1.0, left=1.0, right=1.0)


def test_bottom_margin_of_a_half_empty_page_is_not_larger_than_the_top() -> None:
    words = [w("Hello", 450, 600), w("world", 1630, 600, width=400)]  # x 450..2030
    setup = page_setup(build_page_layout(words, *A4_PX))
    assert (setup.top, setup.bottom) == (2.0, 2.0)
    assert (setup.left, setup.right) == (1.5, 1.5)


def test_text_too_narrow_for_a_page_has_no_page_setup() -> None:
    words = [w("Hello", 450, 600), w("world", 600, 600)]  # 0.8 in wide
    assert page_setup(build_page_layout(words, *A4_PX)) is None


def test_page_without_readable_text_has_no_page_setup() -> None:
    noise = [w("~~", 400, 400, conf=30), w("|", 900, 900, conf=95)]
    assert page_setup(build_page_layout(noise, *A4_PX)) is None
    assert page_setup(build_page_layout([], *A4_PX)) is None


def test_block_spacing_finds_gaps_line_spacing_indents_and_alignment() -> None:
    layout = build_page_layout(_letter_page(), *A4_PX)
    title, prose, signature = block_spacing(layout)
    points = 72 / 300  # one pixel at 300 dpi
    assert title == BlockSpacing(space_before=0.0, line_spacing=14.5, alignment="center")
    # gap above the prose: 500 - (300 + 72) px, less the 20 px between lines of a paragraph
    assert prose.space_before == pytest.approx(round(108 * points * 2) / 2)
    assert prose.line_spacing == 14.5  # 60 px from line to line
    assert (prose.alignment, prose.indent, prose.first_indent) == ("justify", 0.0, 36.0)
    assert signature.space_before == pytest.approx(round(260 * points * 2) / 2)
    assert (signature.alignment, signature.indent) == ("left", 336.0)  # 1400 px from the margin


def test_signature_indent_leaves_room_for_wider_template_text() -> None:
    words = [*_letter_page()[:-2], w("x", 1500, 1000, block=3, line=1, width=600),
             w("y", 1500, 1060, block=3, line=2, width=400)]
    signature = block_spacing(build_page_layout(words, *A4_PX))[-1]
    # 1200 px from the margin, but 1.2 x its 600 px line must still fit in the 1880 px area
    assert signature.indent == pytest.approx(round((1880 - 1.2 * 600) * 72 / 300 * 2) / 2)


def _two_columns() -> list[OcrWord]:
    """Letterhead over two columns (x 300..1150 and 1330..2180), the right column with a
    second paragraph, and a signature block well below the columns."""
    def para(x: int, top: int, lines: int, block: int) -> list[OcrWord]:
        return [w("x", x, top + 60 * n, block=block, line=n + 1, width=850)
                for n in range(lines)]

    letterhead = [w("Republic", 1000, 200, block=1, line=1, width=480),
                  w("Province", 1040, 260, block=1, line=2, width=400)]
    signature = [w("MARIA", 1700, 900, block=9, line=1), w("Kalihim", 1700, 960, block=9, line=2)]
    return [*letterhead, *para(300, 400, 3, 2), *para(1330, 400, 2, 3),
            *para(1330, 600, 2, 4), *signature]


def test_columns_reflow_but_text_around_them_keeps_its_lines() -> None:
    layout = build_page_layout(_two_columns(), *A4_PX)
    assert [b.keep_lines for b in layout.blocks] == [True, False, False, False, True]
    assert column_blocks(layout.blocks) == layout.blocks[1:4]


def test_columns_get_no_indent_and_the_usual_gap_where_they_restart() -> None:
    _, left, right, right2, signature = block_spacing(
        build_page_layout(_two_columns(), *A4_PX))
    assert [(s.alignment, s.indent) for s in (left, right, right2)] == [("left", 0.0)] * 3
    # the right column starts higher than the left one ends: nothing to measure there
    assert right.space_before == round(left.space_before + right2.space_before) / 2
    assert signature.indent > 300 and signature.alignment == "left"


def test_ruled_table_column_widths_are_measured() -> None:
    table = TableRegion(left=300, top=400, width=1200, height=200, row_edges=(400, 500, 600),
                        col_edges=(300, 600, 1500))
    words = [w("No.", 320, 420), w("Name", 620, 420), w("Footer", 300, 800, block=2)]
    layout = build_page_layout(words, *A4_PX, tables=[table])
    spacing = block_spacing(layout)
    assert spacing[0].column_widths == [72.0, 216.0]
    assert spacing[1].column_widths == []


def test_document_keeps_page_setups_and_block_spacing() -> None:
    pages = [build_page_layout(_letter_page(), *A4_PX, page_index=n) for n in range(2)]
    doc = document_from_layout(pages, 70)
    assert len(doc.page_setups) == 2 and doc.page_setups[0].left == 1.0
    title, prose = doc.blocks[0], doc.blocks[1]
    assert title.alignment == "center" and title.space_before == 0.0
    assert (prose.alignment, prose.first_indent, prose.line_spacing) == ("justify", 36.0, 14.5)
    again = EditableDocument.from_json(doc.to_json())
    assert again == doc


def test_documents_saved_before_measurements_still_load() -> None:
    old = {"schema": 2, "blocks": [{"kind": "paragraph", "runs": [{"text": "Hello"}],
                                    "level": 0, "rows": [], "page": 0, "pictures": []}]}
    doc = EditableDocument.from_dict(old)
    assert doc.page_setups == []
    assert doc.blocks == [Block("paragraph", [Run("Hello")])]
    block = doc.blocks[0]
    assert (block.space_before, block.line_spacing, block.alignment) == (None, None, "")
