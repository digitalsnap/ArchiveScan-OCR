"""The mirror copy in Word: the page picture behind, each line a text box where it was printed."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt

from app.config import resources_dir
from app.engine import fontfit
from app.engine.exporters.docx_exporter import EMU_PER_POINT, DocxMetadata
from app.engine.exporters.mirror_docx import NOTE, build_mirror_docx, export_mirror_docx
from app.engine.mirror import MirrorLine, MirrorPage, MirrorRun

TEMPLATE = resources_dir() / "lgu_template.docx"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"


def _page(width: float = 612.0, height: float = 792.0, grey: bool = False) -> MirrorPage:
    picture = np.full((round(height), round(width), 3), 250, np.uint8)
    if not grey:
        picture[:80, :, 2] = 170  # a blue band
    lines = [
        MirrorLine([MirrorRun("Amount to Pay")],
                   fontfit.Fit("Arial", False, 10.0, 388.0, 140.0, 66.0, -0.1), "232323"),
        MirrorLine([MirrorRun("Php "), MirrorRun("1,25O.00", weak=True)],
                   fontfit.Fit("Arial", True, 16.0, 388.0, 162.0, 100.0, 0.2, 95), "232323"),
        MirrorLine([MirrorRun("Total", ai_from="Tota1")],
                   fontfit.Fit("Times New Roman", False, 8.0, 292.0, 387.0, 18.0, 0.0),
                   "FFFFFF"),
    ]
    return MirrorPage(width, height, picture, width, height, lines)


def _anchors(doc) -> list:
    return list(doc.element.body.iter(f"{WP}anchor"))


def _named(doc, start: str) -> list:
    return [a for a in _anchors(doc) if a.find(f"{WP}docPr").get("name").startswith(start)]


def _offset(anchor, axis: str) -> int:
    return int(anchor.find(f"{WP}position{axis}").find(f"{WP}posOffset").text)


def _text(anchor) -> str:
    return "".join(t.text for t in anchor.iter(qn("w:t")))


def test_each_page_is_a_section_with_its_paper_and_no_margins(tmp_path: Path) -> None:
    path = export_mirror_docx([_page(), _page(792.0, 612.0, grey=True)],
                              tmp_path / "mirror.docx", DocxMetadata(title="Bill"))
    doc = Document(str(path))
    assert len(doc.sections) == 2
    for section, (width, height) in zip(doc.sections, ((612, 792), (792, 612)), strict=True):
        assert (section.page_width, section.page_height) == (Pt(width), Pt(height))
        assert section.left_margin == section.top_margin == section.right_margin == 0
        assert section.bottom_margin == 0
    assert doc.core_properties.title == "Bill"


def test_the_page_picture_lies_behind_the_text_at_the_top_left(tmp_path: Path) -> None:
    doc = build_mirror_docx([_page(), _page(grey=True)], DocxMetadata())
    pictures = _named(doc, "Page ")
    assert len(pictures) == 2
    for picture in pictures:
        assert picture.get("behindDoc") == "1"
        assert _offset(picture, "H") == _offset(picture, "V") == 0
        extent = picture.find(f"{WP}extent")
        assert (int(extent.get("cx")), int(extent.get("cy"))) == (612 * EMU_PER_POINT,
                                                                   792 * EMU_PER_POINT)
    types = sorted(p.content_type for p in doc.part.related_parts.values()
                   if p.content_type.startswith("image/"))
    assert types == ["image/jpeg", "image/png"]  # colour as JPEG, grey as PNG


def test_each_line_is_a_text_box_where_it_was_printed() -> None:
    page = _page()
    doc = build_mirror_docx([page], DocxMetadata())
    boxes = _named(doc, "Line ")
    texts = [_text(box) for box in boxes]
    for line in page.lines:
        box = boxes[texts.index(line.text)]
        fit = line.fit
        assert box.get("behindDoc") == "0"
        assert abs(_offset(box, "H") / EMU_PER_POINT - fit.x) < 0.01
        top = fit.baseline - fontfit.word_base(fit.family) * fit.size
        assert abs(_offset(box, "V") / EMU_PER_POINT - top) < 0.01
        assert box.find(".//{*}bodyPr").get("wrap") == "none"
        props = box.find(f".//{qn('w:rPr')}")
        assert props.find(qn("w:rFonts")).get(qn("w:ascii")) == fit.family
        assert props.find(qn("w:sz")).get(qn("w:val")) == str(round(fit.size * 2))
        assert (props.find(qn("w:b")) is not None) == fit.bold
        assert props.find(qn("w:color")).get(qn("w:val")) == line.color
        spacing = props.find(qn("w:spacing"))
        assert (spacing.get(qn("w:val")) if spacing is not None else "0") == str(
            round(fit.spacing * 20))
        stretch = props.find(qn("w:w"))
        assert (int(stretch.get(qn("w:val"))) if stretch is not None else 100) == fit.scale


@pytest.mark.parametrize("approved", [False, True])
def test_review_marks_show_until_approval(approved: bool) -> None:
    doc = build_mirror_docx([_page()], DocxMetadata(), highlight_weak=not approved)
    xml = doc.element.body.xml
    assert ('w:highlight w:val="yellow"' in xml) != approved
    assert ('w:u w:val="dotted"' in xml) != approved


def test_the_footer_note_is_drawn_at_the_bottom_edge() -> None:
    for template, note in ((TEMPLATE, None), (None, NOTE)):
        doc = build_mirror_docx([_page()], DocxMetadata(), template=template)
        boxes = _named(doc, "Line ")
        bottom = max(boxes, key=lambda box: _offset(box, "V"))
        assert _offset(bottom, "V") / EMU_PER_POINT > 770
        if note is None:  # the template's own words, taken out of its footer
            assert "official copy" in _text(bottom)
            assert not "".join(p.text for p in doc.sections[0].footer.paragraphs).strip()
        else:
            assert _text(bottom) == note


def test_text_is_cleaned_for_word(tmp_path: Path) -> None:
    page = _page()
    page.lines = [MirrorLine([MirrorRun("A & B <c>\x07")],
                             fontfit.Fit("Arial", False, 9.0, 40.0, 60.0, 50.0, 0.0))]
    path = export_mirror_docx([page], tmp_path / "clean.docx", DocxMetadata())
    assert "A & B <c>" in [_text(box) for box in _named(Document(str(path)), "Line ")]
