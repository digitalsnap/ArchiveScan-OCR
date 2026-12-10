"""Write the mirror copy (.docx): each page is its own picture with the text drawn back over it.

Each page is a Word section with the paper's size and no margins. The page picture, with the
lifted text taken out (see ``app.engine.mirror``), lies behind the text at the paper's top
left corner, at its size on the paper. Each line of text is a text box with no border, fill,
inner margins or wrapping, anchored to the page where the line was printed. It uses the
fitted font, size, weight, colour, character spacing and stretch. Word puts a text box's
first baseline ``fontfit.word_base`` times the size below the box's top, so each box's top
sits that far above the printed baseline.

Before approval, words to check are highlighted and words automatic correction changed are
marked, as in the flowing copy. The template's footer note is kept, small and grey at the
bottom edge of each page, so a copy that looks like the original is not taken for it. Word
draws a footer under the page picture, so the note is a text box in front instead.
"""

from __future__ import annotations

import io
from collections.abc import Iterable
from itertools import groupby
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
from docx.document import Document as DocxDocument
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.oxml import parse_xml
from docx.shared import Pt
from PIL import Image

from app.engine import fontfit
from app.engine.exporters.docx_exporter import (
    AI_MARK_FILL,
    AI_MARK_LINE,
    EMU_PER_POINT,
    SHAPE_NS,
    WPS_URI,
    DocxMetadata,
    _make_spacer,
    _set_properties,
    _start_document,
    clean_text,
)
from app.engine.mirror import MirrorLine, MirrorPage, MirrorRun
from app.fsutil import atomic_path

PICTURE_NS = ('xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
PICTURE_URI = "http://schemas.openxmlformats.org/drawingml/2006/picture"
JPEG_QUALITY = 90       # colour page pictures; grey ones are PNG (as the review images)
BOX_HEIGHT = 2.0        # font sizes: a text box's height (as when Word was measured)
BOX_ROOM = 2.0          # font sizes: room left after a line, so a longer edit still fits
NOTE_SIZE = 6.0         # points: the footer note's size...
NOTE_COLOUR = "6E6E6E"  # ... and colour
NOTE_EDGE = 4.0         # points: the note's lowest letters above the paper's bottom edge
NOTE = ("Text produced by ArchiveScan OCR from a scanned record. "
        "The scanned original remains the official copy.")  # without a template footer


def _emu(points: float) -> int:
    return round(points * EMU_PER_POINT)


def _picture(background: np.ndarray) -> tuple[bytes, str]:
    """The page picture as JPEG (colour) or PNG (grey)."""
    out = io.BytesIO()
    grey = background.ndim == 2 or bool(
        (background[..., 0] == background[..., 1]).all()
        and (background[..., 1] == background[..., 2]).all())
    if grey:
        plain = background if background.ndim == 2 else background[..., 0]
        Image.fromarray(np.ascontiguousarray(plain)).save(out, format="PNG")
        return out.getvalue(), "png"
    Image.fromarray(np.ascontiguousarray(background)).save(out, format="JPEG",
                                                          quality=JPEG_QUALITY)
    return out.getvalue(), "jpg"


def _background_run(doc: DocxDocument, page: MirrorPage, number: int, shape_id: int):
    """A run holding the page picture, behind the text at the paper's top left corner."""
    data, kind = _picture(page.background)
    rel_id, _ = doc.part.get_or_add_image(io.BytesIO(data))
    cx, cy = _emu(page.image_width), _emu(page.image_height)
    return parse_xml(
        f'<w:r {SHAPE_NS} {PICTURE_NS}><w:drawing>'
        f'<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        f'relativeHeight="{shape_id}" behindDoc="1" locked="1" layoutInCell="1" '
        f'allowOverlap="1"><wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:wrapNone/><wp:docPr id="{shape_id}" name="Page {number} picture"/>'
        f'<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/>'
        f'</wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="{PICTURE_URI}"><pic:pic>'
        f'<pic:nvPicPr><pic:cNvPr id="{shape_id}" name="page-{number}.{kind}"/><pic:cNvPicPr/>'
        f'</pic:nvPicPr><pic:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/>'
        f'</a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
        f'<a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
        f'</a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:anchor>'
        f'</w:drawing></w:r>')


def _mark(run: MirrorRun, highlight: bool) -> str:
    if not highlight:
        return ""
    return "weak" if run.weak else "ai" if run.ai_from else ""


def _run_xml(text: str, line: MirrorLine, mark: str) -> str:
    """One run of a line, in the schema's order of run properties."""
    fit = line.fit
    half_points = round(fit.size * 2)
    props = [f'<w:rFonts w:ascii="{fit.family}" w:hAnsi="{fit.family}" w:cs="{fit.family}"/>']
    if fit.bold:
        props.append("<w:b/><w:bCs/>")
    props.append(f'<w:color w:val="{line.color}"/>')
    twips = round(fit.spacing * 20)
    if twips:
        props.append(f'<w:spacing w:val="{twips}"/>')
    if fit.scale != 100:
        props.append(f'<w:w w:val="{fit.scale}"/>')
    props.append(f'<w:sz w:val="{half_points}"/><w:szCs w:val="{half_points}"/>')
    if mark == "weak":
        props.append('<w:highlight w:val="yellow"/>')
    elif mark == "ai":
        props.append(f'<w:u w:val="dotted" w:color="{AI_MARK_LINE}"/>'
                     f'<w:shd w:val="clear" w:color="auto" w:fill="{AI_MARK_FILL}"/>')
    return (f'<w:r><w:rPr>{"".join(props)}</w:rPr>'
            f'<w:t xml:space="preserve">{escape(clean_text(text))}</w:t></w:r>')


def _line_run(line: MirrorLine, shape_id: int, highlight: bool):
    """A run holding one line as a text box, anchored to the page where it was printed."""
    fit = line.fit
    runs = "".join(_run_xml("".join(r.text for r in group), line, mark)
                   for mark, group in groupby(line.runs, key=lambda r: _mark(r, highlight)))
    top = fit.baseline - fontfit.word_base(fit.family) * fit.size
    width = _emu(max(fit.width, 1.0) + BOX_ROOM * fit.size)
    height = _emu(BOX_HEIGHT * fit.size)
    return parse_xml(
        f'<w:r {SHAPE_NS}><w:drawing>'
        f'<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        f'relativeHeight="{shape_id}" behindDoc="0" locked="0" layoutInCell="1" '
        f'allowOverlap="1"><wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>{_emu(fit.x)}</wp:posOffset>'
        f'</wp:positionH><wp:positionV relativeFrom="page"><wp:posOffset>{_emu(top)}'
        f'</wp:posOffset></wp:positionV><wp:extent cx="{width}" cy="{height}"/>'
        f'<wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
        f'<wp:docPr id="{shape_id}" name="Line {shape_id}"/><wp:cNvGraphicFramePr/>'
        f'<a:graphic><a:graphicData uri="{WPS_URI}"><wps:wsp><wps:cNvSpPr txBox="1"/>'
        f'<wps:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln>'
        f'</wps:spPr><wps:txbx><w:txbxContent><w:p><w:pPr>'
        f'<w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>{runs}'
        f'</w:p></w:txbxContent></wps:txbx><wps:bodyPr rot="0" vert="horz" wrap="none" '
        f'lIns="0" tIns="0" rIns="0" bIns="0" anchor="t" anchorCtr="0"><a:noAutofit/>'
        f'</wps:bodyPr></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>')


def _set_paper(section, page: MirrorPage) -> None:
    section.orientation = WD_ORIENT.LANDSCAPE if page.width > page.height \
        else WD_ORIENT.PORTRAIT
    section.page_width = Pt(page.width)
    section.page_height = Pt(page.height)
    for side in ("top_margin", "bottom_margin", "left_margin", "right_margin",
                 "header_distance", "footer_distance", "gutter"):
        setattr(section, side, 0)


def _take_footer_note(doc: DocxDocument) -> str:
    """The template's footer text, taken out of the footer (it would lie under the page
    picture); the standard note when the template has none."""
    footer = doc.sections[0].footer
    if footer.is_linked_to_previous:
        return NOTE
    text = " ".join(p.text.strip() for p in footer.paragraphs if p.text.strip())
    element = footer._element
    for child in list(element):
        element.remove(child)
    element.append(parse_xml(f'<w:p {SHAPE_NS}/>'))
    return clean_text(text) or NOTE


def footer_note(template: Path | None = None) -> str:
    """The note a mirror copy carries at each page's bottom edge (see ``_take_footer_note``)."""
    return _take_footer_note(_start_document(template))


def _note_line(note: str, page: MirrorPage) -> MirrorLine:
    """The footer note as a line centred at the paper's bottom edge."""
    family = fontfit.DEFAULT_FAMILY
    _, _, right, bottom = fontfit.ink_box(note, family)
    width = right * NOTE_SIZE
    fit = fontfit.Fit(family, False, NOTE_SIZE, round(max(0.0, (page.width - width) / 2), 2),
                      round(page.height - NOTE_EDGE - bottom * NOTE_SIZE, 2),
                      round(width, 2), 0.0)
    return MirrorLine([MirrorRun(note)], fit, NOTE_COLOUR)


def build_mirror_docx(pages: Iterable[MirrorPage], metadata: DocxMetadata, *,
                      highlight_weak: bool = True, template: Path | None = None
                      ) -> DocxDocument:
    """Build the mirror copy in memory, one section per page (``pages`` may be made one
    at a time: each page picture is packed as soon as its page is reached)."""
    doc = _start_document(template)
    note = _take_footer_note(doc)
    shape_id = 1
    for number, page in enumerate(pages, start=1):
        if number == 1:
            section = doc.sections[0]
        else:
            section = doc.add_section(WD_SECTION.NEW_PAGE)  # keeps the template's footer
            _make_spacer(doc.paragraphs[-1])  # the paragraph that ends the previous page
        _set_paper(section, page)
        paragraph = doc.add_paragraph()
        _make_spacer(paragraph)
        paragraph._p.append(_background_run(doc, page, number, shape_id))
        shape_id += 1
        for line in page.lines:
            if not line.text.strip():
                continue
            paragraph._p.append(_line_run(line, shape_id, highlight_weak))
            shape_id += 1
        paragraph._p.append(_line_run(_note_line(note, page), shape_id, False))
        shape_id += 1
    _set_properties(doc, metadata)
    return doc


def export_mirror_docx(pages: Iterable[MirrorPage], out_path: Path, metadata: DocxMetadata,
                       *, highlight_weak: bool = True, template: Path | None = None) -> Path:
    """Write ``out_path`` atomically (see :func:`build_mirror_docx`)."""
    doc = build_mirror_docx(pages, metadata, highlight_weak=highlight_weak, template=template)
    with atomic_path(out_path) as tmp:
        doc.save(str(tmp))
    return out_path
