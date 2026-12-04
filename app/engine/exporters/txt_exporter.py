"""Plain-text (.txt) export."""

from __future__ import annotations

from pathlib import Path

from app.engine.document import EditableDocument
from app.fsutil import atomic_write_text


def export_txt(document: EditableDocument, out_path: Path) -> Path:
    """Write the document's plain text as UTF-8 with Windows line endings, atomically."""
    text = document.plain_text().replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n"
    atomic_write_text(out_path, text)
    return out_path
