"""Editable document model: the text a person reviews, saves and exports.

It starts as the OCR layout and is then changed by the review editor. Each word run keeps a
``ref`` (``"<page>:<word index>"``) back to its OCR box so the editor can highlight the word
on the scan, and a ``weak`` flag for low-confidence words that still need checking. A word
changed by automatic correction keeps the OCR reading in ``ai_from`` until it is approved.

Pictures cut from the scan (logos, seals, banners) are files in the record folder. A
``picture`` block holds pictures on their own line; a heading or paragraph with pictures is a
letterhead-style row with its pictures on the left and right of the text.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from app.engine.geometry import BlockSpacing, PageSetup, block_spacing, page_setup
from app.engine.layout import FigureBlock, PageLayout, Paragraph, TableBlock

BlockKind = Literal["heading", "paragraph", "table", "page_break", "picture"]
SCHEMA = 4  # 4: Run.ai_from
SIDE_SHARE = 0.38  # a lone picture left of this share of the page width is left-aligned


@dataclass
class Run:
    """A stretch of text with the same review state."""

    text: str
    ref: str | None = None
    weak: bool = False
    ai_from: str | None = None  # the OCR reading, when automatic correction changed the word


@dataclass
class Picture:
    """An image cut from the scan, saved in the record folder."""

    path: str          # POSIX path relative to the record folder
    width: int         # pixels
    height: int
    dpi: int = 300
    align: str = "center"  # picture block: left/center/right; beside text: left/right side

    @property
    def width_inches(self) -> float:
        """Printed width."""
        return self.width / max(1, self.dpi)

    def resolve(self, root: Path | None) -> Path | None:
        """The picture's file inside ``root`` (never outside it), or None when missing."""
        if root is None:
            return None
        base = root.resolve()
        path = (base / self.path).resolve()
        if base not in path.parents or not path.is_file():
            return None
        return path

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Picture:
        """Rebuild from :func:`dataclasses.asdict` output, ignoring unknown keys."""
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Block:
    """A heading, paragraph, table, picture line or page break.

    The spacing fields are measured on the scan (in points); None/0/"" mean "not measured"
    and leave the Word template's own spacing.
    """

    kind: BlockKind
    runs: list[Run] = field(default_factory=list)
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)
    page: int = 0
    pictures: list[Picture] = field(default_factory=list)
    space_before: float | None = None  # gap above the block, beyond normal line spacing
    line_spacing: float | None = None  # from one line to the next
    indent: float = 0.0                # left indent from the margin
    first_indent: float = 0.0          # first line's extra indent (negative: hanging)
    alignment: str = ""                # "left", "center", "right", "justify" or ""
    column_widths: list[float] = field(default_factory=list)  # table columns

    def set_spacing(self, spacing: BlockSpacing) -> None:
        """Take over spacing measured on the scan."""
        self.space_before = spacing.space_before
        self.line_spacing = spacing.line_spacing
        self.indent = spacing.indent
        self.first_indent = spacing.first_indent
        self.alignment = spacing.alignment
        self.column_widths = list(spacing.column_widths)

    @property
    def text(self) -> str:
        """Plain text of the block (table cells tab-separated, one row per line)."""
        if self.kind == "table":
            return "\n".join("\t".join(row) for row in self.rows)
        return "".join(run.text for run in self.runs)

    @property
    def centred(self) -> bool:
        """True for text set line by line (letterheads) or headings: shown centred in a row."""
        return self.kind == "heading" or any("\n" in run.text for run in self.runs)


@dataclass
class EditableDocument:
    """Ordered blocks for all pages of a record, and each page's paper and margins."""

    blocks: list[Block] = field(default_factory=list)
    page_setups: list[PageSetup | None] = field(default_factory=list)  # by page; None: unknown

    def plain_text(self) -> str:
        """Text for search and .txt export: blank line between blocks, a marker between pages."""
        parts: list[str] = []
        page_no = 1
        for block in self.blocks:
            if block.kind == "page_break":
                page_no += 1
                parts.append(f"--- Page {page_no} ---")
            elif block.text.strip():
                parts.append(block.text.strip())
        return "\n\n".join(parts)

    def weak_count(self) -> int:
        """Number of runs still flagged as low-confidence."""
        return sum(1 for b in self.blocks for r in b.runs if r.weak)

    def ai_count(self) -> int:
        """Number of words changed by automatic correction (still marked)."""
        return sum(1 for b in self.blocks for r in b.runs if r.ai_from is not None)

    def clear_weak(self) -> None:
        """Mark every run as checked (used when a record is approved)."""
        for block in self.blocks:
            for run in block.runs:
                run.weak = False

    def to_dict(self) -> dict[str, Any]:
        """Plain dict for JSON storage."""
        return {"schema": SCHEMA, "blocks": [asdict(b) for b in self.blocks],
                "pages": [s.to_dict() if s else None for s in self.page_setups]}

    def to_json(self) -> str:
        """Compact JSON string."""
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EditableDocument:
        """Rebuild from :meth:`to_dict` output."""
        blocks = []
        for raw in data.get("blocks", []):
            runs = [Run(**{k: r[k] for k in Run.__dataclass_fields__ if k in r})
                    for r in raw.get("runs", [])]
            pictures = [Picture.from_dict(p) for p in raw.get("pictures", [])]
            blocks.append(Block(kind=raw["kind"], runs=runs, level=raw.get("level", 0),
                                rows=raw.get("rows", []), page=raw.get("page", 0),
                                pictures=pictures, space_before=raw.get("space_before"),
                                line_spacing=raw.get("line_spacing"),
                                indent=raw.get("indent", 0.0),
                                first_indent=raw.get("first_indent", 0.0),
                                alignment=raw.get("alignment", ""),
                                column_widths=raw.get("column_widths", [])))
        setups = [PageSetup.from_dict(s) if s else None for s in data.get("pages", [])]
        return cls(blocks, setups)

    def pictures(self) -> list[Picture]:
        """Every picture in the document, in order."""
        return [p for block in self.blocks for p in block.pictures]

    @classmethod
    def from_json(cls, text: str) -> EditableDocument:
        """Rebuild from :meth:`to_json` output."""
        return cls.from_dict(json.loads(text))


def _paragraph_runs(paragraph: Paragraph, page: int, threshold: float) -> list[Run]:
    """Word runs separated by spaces; lines separated by "\\n" when breaks are intentional."""
    runs: list[Run] = []
    for line_no, line in enumerate(paragraph.lines):
        if line_no:
            runs.append(Run("\n" if paragraph.keep_lines else " "))
        for n, (idx, word) in enumerate(zip(line.indices, line.words, strict=True)):
            if n:
                runs.append(Run(" "))
            runs.append(Run(word.text, ref=f"{page}:{idx}", weak=word.conf < threshold))
    return runs


PictureMap = Mapping[tuple[int, int], Picture]  # (page index, figure index) -> saved picture


def _figure_blocks(block: FigureBlock, page: PageLayout, threshold: float,
                   pictures: PictureMap) -> list[Block]:
    """A picture line, or a letterhead row of text with its pictures at the sides."""
    found = [(figure, pictures[(page.page_index, index)]) for index, figure in block.figures
             if (page.page_index, index) in pictures]
    if not block.paragraphs:
        if not found:
            return []
        placed = []
        for figure, picture in found:
            share = figure.center[0] / max(1, page.width)
            align = "left" if share < SIDE_SHARE else "right" if share > 1 - SIDE_SHARE \
                else "center"
            placed.append(dataclasses.replace(picture, align=align))
        return [Block(kind="picture", page=page.page_index, pictures=placed)]
    runs: list[Run] = []
    for n, para in enumerate(block.paragraphs):
        if n:
            runs.append(Run("\n"))
        runs += _paragraph_runs(para, page.page_index, threshold)
    centre = block.text_center()
    sides = [dataclasses.replace(picture, align="left" if figure.center[0] < centre else "right")
             for figure, picture in found]
    heading = all(p.kind == "heading" for p in block.paragraphs)
    return [Block(kind="heading" if heading else "paragraph", page=page.page_index, runs=runs,
                  level=min(p.level for p in block.paragraphs) if heading else 0,
                  pictures=sides)]


def document_from_layout(pages: list[PageLayout], threshold: float,
                         pictures: PictureMap | None = None) -> EditableDocument:
    """Turn page layouts into an editable document, flagging words below ``threshold``.

    ``pictures`` holds the saved picture for each figure; figures without one are left out
    (their text beside them is kept).
    """
    doc = EditableDocument()
    for n, page in enumerate(pages):
        if n:
            doc.blocks.append(Block(kind="page_break", page=page.page_index))
        doc.page_setups.append(page_setup(page))
        for block, spacing in zip(page.blocks, block_spacing(page), strict=True):
            if isinstance(block, FigureBlock):
                made = _figure_blocks(block, page, threshold, pictures or {})
            elif isinstance(block, TableBlock):
                made = [Block(kind="table", rows=block.rows_text(), page=page.page_index)]
            elif block.kind == "heading":
                made = [Block(kind="heading", level=block.level, page=page.page_index,
                              runs=_paragraph_runs(block, page.page_index, threshold))]
            else:
                made = [Block(kind="paragraph", page=page.page_index,
                              runs=_paragraph_runs(block, page.page_index, threshold))]
            for item in made:
                item.set_spacing(spacing)
            doc.blocks += made
    return doc
