"""Form drawings: lines and boxes traced from the page, print read on a second look, and the
shapes placed with their rows, saved, and drawn in the Word file."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from docx import Document
from docx.oxml.ns import qn

from app.engine.document import Block, EditableDocument, Run, document_from_layout
from app.engine.drawing import INK, Drawn, off_drawn, trace_lines
from app.engine.exporters.docx_exporter import DocxMetadata, export_docx
from app.engine.forms import unread_text
from app.engine.geometry import Shape, block_spacing
from app.engine.layout import FormRow, PageLayout, TabStop
from app.engine.ocr.base import OcrWord
from app.engine.pipeline import read_again
from tests.fakes import FakeEngine

DPI = 300
PAPER, PRINT = 235, 40


def _page() -> np.ndarray:
    """A greyscale form: a rule, a photo box, a dotted line, a squiggle of handwriting,
    a word with a line through it, and the shadow along the photo's left edge."""
    page = np.full((1500, 1500), PAPER, np.uint8)
    cv2.line(page, (200, 300), (1300, 300), PRINT, 3)                  # section rule
    cv2.rectangle(page, (700, 500), (1000, 800), PRINT, 3)             # box for an ID photo
    for x in range(200, 1300, 20):                                     # dotted fill-in line
        cv2.rectangle(page, (x, 1150), (x + 5, 1155), PRINT, -1)
    xs = np.arange(200, 500)
    wave = np.stack([xs, 1000 + 40 * np.sin(xs / 10)], axis=1).astype(np.int32)
    cv2.polylines(page, [wave], False, PRINT, 3)                       # handwriting
    cv2.line(page, (600, 1100), (1000, 1100), PRINT, 3)                # struck through a word
    page[:, :20] = 60                                                  # edge shadow
    return page


def test_rules_and_boxes_are_traced_but_not_dots_writing_words_or_shadow() -> None:
    lines, mask = trace_lines(_page(), DPI, keep_out=[(590, 1085, 420, 30)])
    boxes = sorted(d.box for d in lines)
    assert len(lines) == 2
    rule, box = boxes
    assert rule[0] == pytest.approx(200, abs=3) and rule[1] == pytest.approx(299, abs=2)
    assert rule[2] == pytest.approx(1100, abs=6) and rule[3] <= 5
    assert box[:2] == pytest.approx((699, 499), abs=2) and box[2] == pytest.approx(303, abs=3)
    photo_box = next(d for d in lines if d.box == box)
    assert len(photo_box.paths) == 2 and photo_box.kind == "line"  # an outline with a hole
    assert mask[300, 700] and mask[650, 700] and not mask[650, 850]  # the box is not filled
    assert not mask[1150:1156].any() and not mask[960:1041, 200:500].any()


def test_fill_in_lines_on_or_beside_a_drawn_line_are_not_tab_leaders() -> None:
    _, mask = trace_lines(_page(), DPI)
    fill_lines = [(200, 298, 1100, 4),   # the rule itself
                  (200, 310, 500, 4),    # its shadow, just below it
                  (200, 1300, 400, 4)]   # a real fill-in line
    assert off_drawn(fill_lines, mask, DPI) == [(200, 1300, 400, 4)]


def test_print_the_engine_passed_over_is_found_and_read_again() -> None:
    page = np.full((600, 1000), 255, np.uint8)
    page[100:130, 100:300] = 0                                  # a word read surely
    for x in range(100, 225, 25):                                # small print not read
        page[300:325, x:x + 15] = 0
    page[500:503, 100:500] = 0                                   # a line, not letters
    sure = [OcrWord("NAME", 100, 100, 200, 30, 95.0)]
    boxes = unread_text(page, sure, DPI)
    assert len(boxes) == 1
    x, y, w, h = boxes[0]
    assert x <= 100 and y <= 300 and x + w >= 215 and y + h >= 325
    assert y > 130 and y + h < 500

    class StripEngine(FakeEngine):
        def recognize(self, image, languages, dpi=None):
            self.strip = image
            gap = max(20, DPI // 8)
            return [OcrWord("(NOT", gap + 12, gap + 10, 40, 25, 91.0),
                    OcrWord("~", gap + 60, gap + 10, 10, 25, 95.0),      # no letters
                    OcrWord("RELATED", gap + 70, gap + 10, 60, 25, 30.0)]  # unsure

    engine = StripEngine()
    found = read_again(engine, page, boxes, "eng", DPI)
    assert engine.strip.shape[1] == w + 2 * max(20, DPI // 8)
    assert [(f.text, f.left, f.top) for f in found] == [("(NOT", x + 12, y + 10)]
    assert read_again(engine, page, [], "eng", DPI) == []


def _form_layout() -> PageLayout:
    rows = [FormRow([[(0, OcrWord("NAME", 300, 400, 120, 30, 95.0))], TabStop(1500, True)],
                    (300, 400, 1500, 430), text_height=30),
            FormRow([[(1, OcrWord("AGE", 300, 600, 90, 30, 95.0))], TabStop(1500, True)],
                    (300, 600, 1500, 630), text_height=30)]
    rule = Drawn((((300, 500), (1500, 500), (1500, 503), (300, 503)),))
    box = Drawn((((1700, 380), (2100, 380), (2100, 700), (1700, 700)),
                 ((1703, 383), (2097, 383), (2097, 697), (1703, 697))))
    return PageLayout(0, 2550, 3300, rows, dpi=DPI, drawn=[rule, box])


def test_shapes_go_with_the_nearest_row_measured_from_margin_and_baseline() -> None:
    layout = _form_layout()
    spacing = block_spacing(layout)
    first, second = spacing
    assert [len(s.shapes) for s in spacing] == [1, 1]
    # by their middles: the rule (y 501) is nearest row 1's baseline (y 430), the box
    # (y 540) row 2's (y 630)
    rule, box = first.shapes[0], second.shapes[0]
    assert box.fill == INK and len(box.paths) == 2 and len(rule.paths) == 1
    assert rule.paths[0][0][1] == pytest.approx((500 - 430) / DPI * 72, abs=0.1)
    assert box.paths[0][0][1] == pytest.approx((380 - 630) / DPI * 72, abs=0.1)
    # across: from the left margin, like the rows' tab stops
    assert box.paths[0][1][0] - box.paths[0][0][0] == pytest.approx(400 / DPI * 72, abs=0.5)
    xs = [x for path in box.paths for x, _ in path] + [x for x, _ in rule.paths[0]]
    assert min(xs) >= 0


def test_shapes_are_saved_with_the_document_and_drawn_in_word(tmp_path) -> None:
    doc = document_from_layout([_form_layout()], 70)
    shaped = [b for b in doc.blocks if b.shapes]
    assert len(shaped) == 2
    again = EditableDocument.from_json(doc.to_json())
    assert again == doc
    assert again.blocks[0].shapes[0] == doc.blocks[0].shapes[0]
    assert Shape.from_dict({"paths": [[[1, 2], [3, 4], [5, 6]]]}).fill == INK

    path = export_docx(doc, tmp_path / "form.docx", DocxMetadata(title="Form"))
    body = Document(str(path)).element.body
    anchors = body.findall(".//" + qn("wp:anchor"))
    assert len(anchors) == 2
    for anchor in anchors:
        assert anchor.get("behindDoc") == "1"
        assert anchor.find(qn("wp:positionH")).get("relativeFrom") == "margin"
        assert anchor.find(qn("wp:positionV")).get("relativeFrom") == "line"
        assert anchor.find(".//" + qn("a:srgbClr")).get("val") == INK
        assert anchor.find(".//" + qn("a:custGeom")) is not None
    ids = {a.find(qn("wp:docPr")).get("id") for a in anchors}
    assert len(ids) == 2  # every drawing has its own id
    paths = [a.findall(".//" + qn("a:moveTo")) for a in anchors]
    assert sorted(len(p) for p in paths) == [1, 2]  # the box keeps its hole


def test_a_shape_with_no_outline_is_not_drawn(tmp_path) -> None:
    block = Block("paragraph", [Run("NAME", "0:0")], tabs=[(300.0, True)], font_size=8.5,
                  shapes=[Shape([])])
    path = export_docx(EditableDocument([block]), tmp_path / "f.docx", DocxMetadata(title="F"))
    assert not Document(str(path)).element.body.findall(".//" + qn("wp:anchor"))
