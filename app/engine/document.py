"""Editable document model: the text a person reviews, saves and exports.

It starts as the OCR layout and is then changed by the review editor. Each word run keeps a
``ref`` (``"<page>:<word index>"``) back to its OCR box so the editor can highlight the word
on the scan, and a ``weak`` flag for low-confidence words that still need checking.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from app.engine.layout import PageLayout, Paragraph, TableBlock

BlockKind = Literal["heading", "paragraph", "table", "page_break"]
SCHEMA = 1


@dataclass
class Run:
    """A stretch of text with the same review state."""

    text: str
    ref: str | None = None
    weak: bool = False


@dataclass
class Block:
    """A heading, paragraph, table or page break."""

    kind: BlockKind
    runs: list[Run] = field(default_factory=list)
    level: int = 0
    rows: list[list[str]] = field(default_factory=list)
    page: int = 0

    @property
    def text(self) -> str:
        """Plain text of the block (table cells tab-separated, one row per line)."""
        if self.kind == "table":
            return "\n".join("\t".join(row) for row in self.rows)
        return "".join(run.text for run in self.runs)


@dataclass
class EditableDocument:
    """Ordered blocks for all pages of a record."""

    blocks: list[Block] = field(default_factory=list)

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

    def clear_weak(self) -> None:
        """Mark every run as checked (used when a record is approved)."""
        for block in self.blocks:
            for run in block.runs:
                run.weak = False

    def to_dict(self) -> dict[str, Any]:
        """Plain dict for JSON storage."""
        return {"schema": SCHEMA, "blocks": [asdict(b) for b in self.blocks]}

    def to_json(self) -> str:
        """Compact JSON string."""
        return json.dumps(self.to_dict(), ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EditableDocument:
        """Rebuild from :meth:`to_dict` output."""
        blocks = []
        for raw in data.get("blocks", []):
            runs = [Run(**r) for r in raw.get("runs", [])]
            blocks.append(Block(kind=raw["kind"], runs=runs, level=raw.get("level", 0),
                                rows=raw.get("rows", []), page=raw.get("page", 0)))
        return cls(blocks)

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


def document_from_layout(pages: list[PageLayout], threshold: float) -> EditableDocument:
    """Turn page layouts into an editable document, flagging words below ``threshold``."""
    doc = EditableDocument()
    for n, page in enumerate(pages):
        if n:
            doc.blocks.append(Block(kind="page_break", page=page.page_index))
        for block in page.blocks:
            if isinstance(block, TableBlock):
                doc.blocks.append(Block(kind="table", rows=block.rows_text(),
                                        page=page.page_index))
            elif block.kind == "heading":
                doc.blocks.append(Block(kind="heading", level=block.level, page=page.page_index,
                                        runs=_paragraph_runs(block, page.page_index, threshold)))
            else:
                doc.blocks.append(Block(kind="paragraph", page=page.page_index,
                                        runs=_paragraph_runs(block, page.page_index, threshold)))
    return doc
