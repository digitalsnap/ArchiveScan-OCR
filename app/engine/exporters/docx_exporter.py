"""Write an editable Word (.docx) file straight from the OCR document model (no PDF step).

Pictures cut from the scan are placed as inline pictures: a picture line is a paragraph
aligned like the original, and a letterhead row (logo | text | logo) is a borderless table.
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
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.image.exceptions import UnrecognizedImageError
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Inches
from docx.table import Table
from docx.text.paragraph import Paragraph as DocxParagraph

from app.engine.document import Block, EditableDocument, Picture
from app.fsutil import atomic_path

log = logging.getLogger(__name__)

_XML_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1fï¿¾ï¿¿]")
ALIGNMENT = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
             "right": WD_ALIGN_PARAGRAPH.RIGHT}
SIDE_SHARE = 0.25     # a picture beside text takes at most this share of the text width
SIDE_PAD_INCHES = 0.2  # room around side pictures (cell margins)
DEFAULT_TEXT_WIDTH = 6.5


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


def _add_runs(paragraph: DocxParagraph, block: Block, highlight_weak: bool) -> None:
    """Add the block's runs, merging neighbours with the same highlight state."""
    for weak, group in groupby(block.runs, key=lambda r: highlight_weak and r.weak):
        text = clean_text("".join(r.text for r in group))
        if not text:
            continue
        run = paragraph.add_run(text)
        if weak:
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW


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
        paragraph.alignment = ALIGNMENT.get(picture.align, WD_ALIGN_PARAGRAPH.CENTER)
        _add_picture(paragraph, path, picture, width)
        return
    share = width / len(found)
    table = _borderless_table(doc, [share] * len(found))
    for cell, (picture, path) in zip(table.rows[0].cells, found, strict=True):
        paragraph = cell.paragraphs[0]
        paragraph.alignment = ALIGNMENT.get(picture.align, WD_ALIGN_PARAGRAPH.CENTER)
        _add_picture(paragraph, path, picture, share - SIDE_PAD_INCHES)
    doc.add_paragraph()


def _add_row(doc: DocxDocument, block: Block, root: Path | None, style: str,
             highlight_weak: bool) -> bool:
    """Letterhead row: pictures | text | pictures. False when no picture file is found."""
    found = [(p, path) for p in block.pictures if (path := p.resolve(root))]
    if not found:
        return False
    width = _text_width(doc)
    limit = width * SIDE_SHARE
    side = max(min(p.width_inches, limit) for p, _ in found) + SIDE_PAD_INCHES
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
    if block.centred:
        text.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_runs(text, block, highlight_weak)
    doc.add_paragraph()
    return True


def build_docx(document: EditableDocument, metadata: DocxMetadata, *,
               highlight_weak: bool = True, template: Path | None = None,
               image_root: Path | None = None) -> DocxDocument:
    """Build the python-docx Document in memory.

    Picture paths are relative to ``image_root`` (the record folder); without it, or when a
    file is missing, pictures are left out and their text is kept.
    """
    doc = _start_document(template)
    for block in document.blocks:
        style = _style_or_default(doc, f"Heading {min(max(block.level, 1), 3)}") \
            if block.kind == "heading" else "Normal"
        if block.kind == "page_break":
            doc.add_page_break()
        elif block.kind == "picture":
            _add_picture_line(doc, block, image_root)
        elif block.pictures and _add_row(doc, block, image_root, style, highlight_weak):
            continue
        elif block.kind == "table":
            if not block.rows:
                continue
            cols = max(len(r) for r in block.rows)
            table = doc.add_table(rows=len(block.rows), cols=cols)
            table.style = _style_or_default(doc, "Table Grid", fallback="Normal Table")
            for r, row in enumerate(block.rows):
                for c, value in enumerate(row):
                    table.cell(r, c).text = clean_text(value)
            doc.add_paragraph()
        else:
            _add_runs(doc.add_paragraph(style=style), block, highlight_weak)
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
