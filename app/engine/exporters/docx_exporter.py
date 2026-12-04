"""Write an editable Word (.docx) file straight from the OCR document model (no PDF step).

Pictures cut from the scan are placed as inline pictures: a picture line is a paragraph
aligned like the original, and a letterhead row (logo | text | logo) is a borderless table.

When the document carries measurements from the scan, each page becomes a Word section with
the scan's paper size and margins, and each paragraph gets the measured space above it, line
spacing, indents and alignment. Fonts stay the template's. Documents without measurements
(saved by older versions) keep the template's page and paragraph spacing.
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
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX, WD_LINE_SPACING, WD_UNDERLINE
from docx.image.exceptions import UnrecognizedImageError
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.section import Section
from docx.shared import Emu, Inches, Pt
from docx.table import Table
from docx.text.paragraph import Paragraph as DocxParagraph
from docx.text.run import Run as DocxRun

from app.engine.document import Block, EditableDocument, Picture
from app.engine.geometry import PageSetup
from app.fsutil import atomic_path

log = logging.getLogger(__name__)

_XML_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1fï¿¾ï¿¿]")
AI_MARK_FILL = "DDCFF4"  # the review screen's mark (app.ui.theme.AI_MARK_BG)
AI_MARK_LINE = "6A4FA3"  # app.ui.theme.AI_MARK_LINE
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


def _mark_ai_change(run: DocxRun) -> None:
    """Shade a word automatic correction changed and give it a dotted underline."""
    run.font.underline = WD_UNDERLINE.DOTTED
    rpr = run._r.get_or_add_rPr()
    rpr.find(qn("w:u")).set(qn("w:color"), AI_MARK_LINE)
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), AI_MARK_FILL)
    rpr.insert_element_before(shading, "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em",
                              "w:lang", "w:eastAsianLayout", "w:specVanish", "w:oMath")


def _add_runs(paragraph: DocxParagraph, block: Block, highlight_weak: bool) -> None:
    """Add the block's runs, merging neighbours with the same mark. Before approval, words to
    check are highlighted yellow and words automatic correction changed are shaded."""
    def mark(run) -> str:
        if not highlight_weak:
            return ""
        return "weak" if run.weak else "ai" if run.ai_from else ""

    for kind, group in groupby(block.runs, key=mark):
        text = clean_text("".join(r.text for r in group))
        if not text:
            continue
        run = paragraph.add_run(text)
        if kind == "weak":
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW
        elif kind == "ai":
            _mark_ai_change(run)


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
            _add_runs(paragraph, block, highlight_weak)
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
