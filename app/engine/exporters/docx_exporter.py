"""Write an editable Word (.docx) file straight from the OCR document model (no PDF step).

Pictures cut from the scan are placed as inline pictures: a picture line is a paragraph
aligned like the original, and a letterhead row (logo | text | logo) is a borderless table.

When the document carries measurements from the scan, each page becomes a Word section with
the scan's paper size and margins, and each paragraph gets the measured space above it, line
spacing, indents and alignment. Fonts stay the template's. Documents without measurements
(saved by older versions) keep the template's page and paragraph spacing.

A form row gets the font size measured on the paper and tab stops where its labels sit,
dotted where the paper has a fill-in line, so the form can be filled in in Word. Headings
printed white on a dark bar are written white on dark. The form's lines, boxes and dark bars
are drawn behind the text as shapes anchored to their row, so they move with it.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

from docx import Document as new_docx
from docx.document import Document as DocxDocument
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import (
    WD_ALIGN_PARAGRAPH,
    WD_COLOR_INDEX,
    WD_LINE_SPACING,
    WD_TAB_ALIGNMENT,
    WD_TAB_LEADER,
    WD_UNDERLINE,
)
from docx.image.exceptions import UnrecognizedImageError
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.section import Section
from docx.shared import Emu, Inches, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph as DocxParagraph
from docx.text.run import Run as DocxRun

from app.engine.document import Block, EditableDocument, Picture
from app.engine.drawing import INK
from app.engine.geometry import TAB_ROOM, WORD_DESCENT, WORD_LINE, PageSetup, Shape
from app.fsutil import atomic_path

log = logging.getLogger(__name__)

_XML_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1fï¿¾ï¿¿]")
AI_MARK_FILL = "DDCFF4"  # the review screen's mark (app.ui.theme.AI_MARK_BG)
AI_MARK_LINE = "6A4FA3"  # app.ui.theme.AI_MARK_LINE
BAR_FILL = INK           # a dark heading bar (app.ui.theme.INK), with white letters
EMU_PER_POINT = 12700
SHAPE_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"')
WPS_URI = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
ALIGNMENT = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
             "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}
SIDE_SHARE = 0.25     # a picture beside text takes at most this share of the text width
SIDE_PAD_INCHES = 0.2  # room around side pictures (cell margins)
DEFAULT_TEXT_WIDTH = 6.5
HEADER_DISTANCE = 0.5  # inches; less when the scan's margin is narrower than twice this
SPACER_POINTS = 1.0    # height of the empty paragraph Word needs after a table


@dataclass
class DocxMetadata:
    """Record metadata written into the Word document properties."""

    title: str = ""
    ref_no: str = ""
    doc_type: str = ""
    office: str = ""
    doc_date: str = ""
    tags: list[str] = field(default_factory=list)
    language: str = ""
    status: str = ""
    author: str = ""
    version: int = 1
    source_note: str = ""


def clean_text(text: str) -> str:
    """Remove characters Word's XML cannot hold."""
    return _XML_INVALID.sub("", text)


def _start_document(template: Path | None) -> DocxDocument:
    """Open the template (or python-docx's default) with an empty body."""
    doc = new_docx(str(template)) if template and template.is_file() else new_docx()
    body = doc.element.body
    for child in list(body):
        if not child.tag.endswith("}sectPr"):
            body.remove(child)
    return doc


def _style_or_default(doc: DocxDocument, name: str, fallback: str = "Normal") -> str:
    names = {s.name for s in doc.styles}
    return name if name in names else fallback


def _shade(run: DocxRun, fill: str) -> None:
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    run._r.get_or_add_rPr().insert_element_before(
        shading, "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang",
        "w:eastAsianLayout", "w:specVanish", "w:oMath")


def _mark_ai_change(run: DocxRun, shade: bool = True) -> None:
    """Shade a word automatic correction changed and give it a dotted underline."""
    run.font.underline = WD_UNDERLINE.DOTTED
    run._r.get_or_add_rPr().find(qn("w:u")).set(qn("w:color"), AI_MARK_LINE)
    if shade:
        _shade(run, AI_MARK_FILL)


def _add_runs(paragraph: DocxParagraph, block: Block, highlight_weak: bool) -> None:
    """Add the block's runs, merging neighbours with the same mark. Before approval, words to
    check are highlighted yellow and words automatic correction changed are shaded. Words
    on a dark bar are white on dark; a measured font size is kept."""
    def mark(run) -> tuple[str, bool]:
        if not highlight_weak:
            return "", run.bar
        return "weak" if run.weak else "ai" if run.ai_from else "", run.bar

    for (kind, bar), group in groupby(block.runs, key=mark):
        runs = list(group)
        text = clean_text("".join(r.text for r in runs))
        if not text:
            continue
        run = paragraph.add_run(text)
        size = block.size_of(runs[0])
        if size:
            run.font.size = Pt(size)
        if bar:
            run.font.bold = True
            run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            _shade(run, BAR_FILL)
        if kind == "weak":
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW
        elif kind == "ai":
            _mark_ai_change(run, shade=not bar)


def _apply_tabs(paragraph: DocxParagraph, block: Block, text_width: float) -> None:
    """Tab stops of a form row (points from the left margin), dotted along fill-in lines."""
    stops = paragraph.paragraph_format.tab_stops
    for position, dotted in block.tabs:
        stops.add_tab_stop(Pt(max(1.0, min(position, text_width - TAB_ROOM))),
                           WD_TAB_ALIGNMENT.LEFT,
                           WD_TAB_LEADER.DOTS if dotted else WD_TAB_LEADER.SPACES)


def _row_lines(paragraph: DocxParagraph, block: Block) -> None:
    """A form row's line as its measured letters need it (the template's 1.15 lines and
    space after would stretch the form), with the space between rows all in space before.

    Word also makes a line as tall as its paragraph mark, so the mark gets the measured size
    too; else a row of small labels, or a blank row, grows to the template's size.
    """
    size = block.font_size or 0.0
    fmt = paragraph.paragraph_format
    fmt.space_after = Pt(0)
    fmt.line_spacing = Pt(WORD_LINE * max(size, block.bar_size or 0.0))
    fmt.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    ppr = paragraph._p.get_or_add_pPr()
    rpr = ppr.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        ppr.insert_element_before(rpr, "w:sectPr", "w:pPrChange")
    for tag in ("w:sz", "w:szCs"):
        element = OxmlElement(tag)
        element.set(qn("w:val"), str(round(size * 2)))
        rpr.append(element)


def _add_shapes(doc: DocxDocument, paragraph: DocxParagraph, block: Block) -> None:
    """Draw a form row's lines and bars behind the text, where they are on the paper.

    Each shape is anchored to the row: across from the margin, down from the top of the
    row's line. Word counts that top from above the space before, and a row's baseline sits
    ``(WORD_LINE - WORD_DESCENT)`` times its size below the line's own top (see geometry),
    while the shapes are measured from the baseline.
    """
    size = max(block.font_size or 0.0, block.bar_size or 0.0)
    baseline = (block.space_before or 0.0) + (WORD_LINE - WORD_DESCENT) * size
    for shape in block.shapes:
        if shape.paths and shape.paths[0]:
            paragraph._p.append(_shape_run(shape, baseline, doc.part.next_id))


def _shape_run(shape: Shape, baseline: float, shape_id: int):
    """A run holding ``shape`` as a Word drawing (filled outline, no border, behind text)."""
    xs = [x for path in shape.paths for x, _ in path]
    ys = [y for path in shape.paths for _, y in path]
    left, top = min(xs), min(ys)
    width = max(1, round((max(xs) - left) * EMU_PER_POINT))
    height = max(1, round((max(ys) - top) * EMU_PER_POINT))

    def emu(value: float, origin: float) -> int:
        return round((value - origin) * EMU_PER_POINT)

    outline = "".join(
        f'<a:moveTo><a:pt x="{emu(path[0][0], left)}" y="{emu(path[0][1], top)}"/></a:moveTo>'
        + "".join(f'<a:lnTo><a:pt x="{emu(x, left)}" y="{emu(y, top)}"/></a:lnTo>'
                  for x, y in path[1:]) + "<a:close/>"
        for path in shape.paths if path)
    fill = re.sub("[^0-9A-Fa-f]", "", shape.fill)[:6] or INK
    return parse_xml(
        f'<w:r {SHAPE_NS}><w:drawing>'
        f'<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        f'relativeHeight="{shape_id}" behindDoc="1" locked="0" layoutInCell="1" '
        f'allowOverlap="1"><wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="margin"><wp:posOffset>{emu(left, 0)}</wp:posOffset>'
        f'</wp:positionH><wp:positionV relativeFrom="line">'
        f'<wp:posOffset>{emu(top, -baseline)}</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{width}" cy="{height}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:wrapNone/><wp:docPr id="{shape_id}" name="Form line {shape_id}"/>'
        f'<wp:cNvGraphicFramePr/><a:graphic><a:graphicData uri="{WPS_URI}"><wps:wsp>'
        f'<wps:cNvSpPr/><wps:spPr><a:xfrm><a:off x="0" y="0"/>'
        f'<a:ext cx="{width}" cy="{height}"/></a:xfrm><a:custGeom><a:avLst/><a:gdLst/>'
        f'<a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/><a:pathLst>'
        f'<a:path w="{width}" h="{height}">{outline}</a:path></a:pathLst></a:custGeom>'
        f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill><a:ln><a:noFill/></a:ln>'
        f'</wps:spPr><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:anchor>'
        f'</w:drawing></w:r>')


def _set_properties(doc: DocxDocument, meta: DocxMetadata) -> None:
    props = doc.core_properties
    props.title = clean_text(meta.title)[:255]
    props.subject = clean_text(meta.doc_type)[:255]
    props.category = clean_text(meta.office)[:255]
    props.keywords = clean_text("; ".join(meta.tags))[:255]
    props.identifier = clean_text(meta.ref_no)[:255]
    props.language = meta.language[:64]
    props.content_status = meta.status[:64]
    props.author = clean_text(meta.author)[:255] or "ArchiveScan OCR"
    props.last_modified_by = props.author
    props.version = str(meta.version)
    props.revision = max(1, meta.version)
    now = dt.datetime.now(dt.UTC).replace(microsecond=0, tzinfo=None)
    props.created = now
    props.modified = now
    comments = [f"Reference number: {meta.ref_no}", f"Document type: {meta.doc_type}",
                f"Office: {meta.office}", f"Document date: {meta.doc_date}",
                f"Language: {meta.language}", f"Status: {meta.status}"]
    if meta.source_note:
        comments.append(meta.source_note)
    props.comments = clean_text("\n".join(comments))


def _text_width(doc: DocxDocument) -> float:
    """Width between the margins, in inches."""
    section = doc.sections[-1]
    if section.page_width is None or section.left_margin is None or \
            section.right_margin is None:
        return DEFAULT_TEXT_WIDTH
    return Emu(section.page_width - section.left_margin - section.right_margin).inches


def _apply_page(section: Section, setup: PageSetup) -> None:
    """Paper size and margins measured on the scan."""
    section.orientation = WD_ORIENT.LANDSCAPE if setup.width > setup.height \
        else WD_ORIENT.PORTRAIT
    section.page_width = Inches(setup.width)
    section.page_height = Inches(setup.height)
    section.top_margin = Inches(setup.top)
    section.bottom_margin = Inches(setup.bottom)
    section.left_margin = Inches(setup.left)
    section.right_margin = Inches(setup.right)
    section.header_distance = Inches(min(HEADER_DISTANCE, setup.top / 2))
    section.footer_distance = Inches(min(HEADER_DISTANCE, setup.bottom / 2))


def _apply_spacing(paragraph: DocxParagraph, block: Block, *, lines: bool = True,
                   place: bool = True) -> None:
    """Space above, line spacing (``lines``), indents and alignment (``place``) measured on
    the scan. Values that were not measured are left to the template."""
    fmt = paragraph.paragraph_format
    if block.space_before is not None:
        fmt.space_before = Pt(block.space_before)
        fmt.space_after = Pt(0)  # the next block's space before holds the whole gap
    if lines and block.line_spacing:
        fmt.line_spacing = Pt(block.line_spacing)
        fmt.line_spacing_rule = WD_LINE_SPACING.AT_LEAST  # larger fonts still fit
    if not place:
        return
    if block.indent:
        fmt.left_indent = Pt(block.indent)
    if block.first_indent:
        fmt.first_line_indent = Pt(block.first_indent)
    if block.alignment in ALIGNMENT:
        paragraph.alignment = ALIGNMENT[block.alignment]


def _make_spacer(paragraph: DocxParagraph, points: float = SPACER_POINTS) -> None:
    """Make an empty paragraph exactly ``points`` high."""
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = Pt(max(SPACER_POINTS, points))
    fmt.line_spacing_rule = WD_LINE_SPACING.EXACTLY


def _space_above(doc: DocxDocument, block: Block) -> None:
    """Measured space above a table or row (tables have no space before of their own)."""
    if block.space_before:
        _make_spacer(doc.add_paragraph(style="Normal"), block.space_before)


def _after_table(doc: DocxDocument, block: Block) -> None:
    """The paragraph Word needs between a table and what follows it."""
    paragraph = doc.add_paragraph()
    if block.space_before is not None:  # measured: the next block's space before is the gap
        _make_spacer(paragraph)


def _set_column_widths(doc: DocxDocument, table: Table, widths: list[float]) -> None:
    """Column widths measured on the scan (points), shrunk to fit between the margins."""
    if not widths or len(widths) != len(table.columns) or min(widths) <= 0:
        return
    scale = min(1.0, _text_width(doc) * 72 / sum(widths))
    table.autofit = False
    for column, width in zip(table.columns, widths, strict=True):
        column.width = Pt(width * scale)
        for cell in column.cells:
            cell.width = Pt(width * scale)


def _add_picture(paragraph: DocxParagraph, path: Path, picture: Picture,
                 max_inches: float) -> None:
    try:
        paragraph.add_run().add_picture(str(path), width=Inches(
            min(picture.width_inches, max_inches)))
    except (UnrecognizedImageError, OSError, ValueError):
        log.warning("A picture file could not be read; it was left out of the Word file")


def _borderless_table(doc: DocxDocument, widths: list[float]) -> Table:
    """One-row table without borders, centred, with fixed column widths (inches)."""
    table = doc.add_table(rows=1, cols=len(widths))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        element = OxmlElement(f"w:{edge}")
        element.set(qn("w:val"), "nil")
        borders.append(element)
    table._tbl.tblPr.insert_element_before(
        borders, "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook", "w:tblCaption",
        "w:tblDescription", "w:tblPrChange")
    for column, cell, width in zip(table.columns, table.rows[0].cells, widths, strict=True):
        column.width = Inches(width)
        cell.width = Inches(width)
    return table


def _add_picture_line(doc: DocxDocument, block: Block, root: Path | None) -> None:
    """Pictures on a line of their own, placed left, centre or right like on the scan."""
    found = [(p, path) for p in block.pictures if (path := p.resolve(root))]
    if not found:
        return
    width = _text_width(doc)
    if len(found) == 1:
        picture, path = found[0]
        paragraph = doc.add_paragraph(style="Normal")
        _apply_spacing(paragraph, block, lines=False, place=False)
        paragraph.alignment = ALIGNMENT.get(picture.align, WD_ALIGN_PARAGRAPH.CENTER)
        _add_picture(paragraph, path, picture, width)
        return
    _space_above(doc, block)
    share = width / len(found)
    table = _borderless_table(doc, [share] * len(found))
    for cell, (picture, path) in zip(table.rows[0].cells, found, strict=True):
        paragraph = cell.paragraphs[0]
        paragraph.alignment = ALIGNMENT.get(picture.align, WD_ALIGN_PARAGRAPH.CENTER)
        _add_picture(paragraph, path, picture, share - SIDE_PAD_INCHES)
    _after_table(doc, block)


def _add_row(doc: DocxDocument, block: Block, root: Path | None, style: str,
             highlight_weak: bool) -> bool:
    """Letterhead row: pictures | text | pictures. False when no picture file is found."""
    found = [(p, path) for p in block.pictures if (path := p.resolve(root))]
    if not found:
        return False
    width = _text_width(doc)
    limit = width * SIDE_SHARE
    side = max(min(p.width_inches, limit) for p, _ in found) + SIDE_PAD_INCHES
    _space_above(doc, block)
    table = _borderless_table(doc, [side, width - 2 * side, side])
    left, middle, right = table.rows[0].cells
    for cell, wanted in ((left, "left"), (right, "right")):
        paragraph = cell.paragraphs[0]
        paragraph.alignment = ALIGNMENT[wanted]
        for picture, path in found:
            if (picture.align == "left") == (wanted == "left"):
                _add_picture(paragraph, path, picture, limit)
    text = middle.paragraphs[0]
    text.style = style
    if block.space_before is not None:  # the space above is outside the table
        text.paragraph_format.space_before = Pt(0)
        text.paragraph_format.space_after = Pt(0)
    if block.line_spacing:
        text.paragraph_format.line_spacing = Pt(block.line_spacing)
        text.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    if block.centred:
        text.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_runs(text, block, highlight_weak)
    _after_table(doc, block)
    return True


def build_docx(document: EditableDocument, metadata: DocxMetadata, *,
               highlight_weak: bool = True, template: Path | None = None,
               image_root: Path | None = None) -> DocxDocument:
    """Build the python-docx Document in memory.

    Picture paths are relative to ``image_root`` (the record folder); without it, or when a
    file is missing, pictures are left out and their text is kept.
    """
    doc = _start_document(template)
    setups = document.page_setups
    if setups and setups[0]:
        _apply_page(doc.sections[0], setups[0])
    page = 0
    for block in document.blocks:
        style = _style_or_default(doc, f"Heading {min(max(block.level, 1), 3)}") \
            if block.kind == "heading" else "Normal"
        if block.kind == "page_break":
            page += 1
            if not setups:
                doc.add_page_break()
                continue
            section = doc.add_section(WD_SECTION.NEW_PAGE)  # keeps the template's footer
            _make_spacer(doc.paragraphs[-1])  # the paragraph that ends the previous page
            if page < len(setups) and setups[page]:
                _apply_page(section, setups[page])
        elif block.kind == "picture":
            _add_picture_line(doc, block, image_root)
        elif block.pictures and _add_row(doc, block, image_root, style, highlight_weak):
            continue
        elif block.kind == "table":
            if not block.rows:
                continue
            cols = max(len(r) for r in block.rows)
            _space_above(doc, block)
            table = doc.add_table(rows=len(block.rows), cols=cols)
            table.style = _style_or_default(doc, "Table Grid", fallback="Normal Table")
            for r, row in enumerate(block.rows):
                for c, value in enumerate(row):
                    table.cell(r, c).text = clean_text(value)
            _set_column_widths(doc, table, block.column_widths)
            _after_table(doc, block)
        else:
            paragraph = doc.add_paragraph(style=style)
            _apply_spacing(paragraph, block)
            if block.tabs:
                _apply_tabs(paragraph, block, _text_width(doc) * 72)
            if block.font_size:
                _row_lines(paragraph, block)
            _add_runs(paragraph, block, highlight_weak)
            if block.shapes:
                _add_shapes(doc, paragraph, block)
    _set_properties(doc, metadata)
    return doc


def export_docx(document: EditableDocument, out_path: Path, metadata: DocxMetadata, *,
                highlight_weak: bool = True, template: Path | None = None,
                image_root: Path | None = None) -> Path:
    """Write ``out_path`` atomically. Weak words are highlighted yellow when ``highlight_weak``.

    Pictures are read from ``image_root`` (see :func:`build_docx`).
    """
    doc = build_docx(document, metadata, highlight_weak=highlight_weak, template=template,
                     image_root=image_root)
    with atomic_path(out_path) as tmp:
        doc.save(str(tmp))
    return out_path
