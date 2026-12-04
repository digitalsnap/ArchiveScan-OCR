"""Write an editable Word (.docx) file straight from the OCR document model (no PDF step)."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

from docx import Document as new_docx
from docx.document import Document as DocxDocument
from docx.enum.text import WD_COLOR_INDEX
from docx.text.paragraph import Paragraph as DocxParagraph

from app.engine.document import Block, EditableDocument
from app.fsutil import atomic_path

_XML_INVALID = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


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


def build_docx(document: EditableDocument, metadata: DocxMetadata, *,
               highlight_weak: bool = True, template: Path | None = None) -> DocxDocument:
    """Build the python-docx Document in memory."""
    doc = _start_document(template)
    for block in document.blocks:
        if block.kind == "page_break":
            doc.add_page_break()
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
        elif block.kind == "heading":
            style = _style_or_default(doc, f"Heading {min(max(block.level, 1), 3)}")
            _add_runs(doc.add_paragraph(style=style), block, highlight_weak)
        else:
            _add_runs(doc.add_paragraph(style="Normal"), block, highlight_weak)
    _set_properties(doc, metadata)
    return doc


def export_docx(document: EditableDocument, out_path: Path, metadata: DocxMetadata, *,
                highlight_weak: bool = True, template: Path | None = None) -> Path:
    """Write ``out_path`` atomically. Weak words are highlighted yellow when ``highlight_weak``."""
    doc = build_docx(document, metadata, highlight_weak=highlight_weak, template=template)
    with atomic_path(out_path) as tmp:
        doc.save(str(tmp))
    return out_path
