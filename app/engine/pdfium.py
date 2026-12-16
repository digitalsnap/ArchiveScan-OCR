"""One lock for every use of PDFium.

PDFium (pypdfium2) may not be called from two threads at the same time, not even for two
different files: doing so can crash the whole program. Two records are read at once, and
small page previews are made beside them, so every call goes through this lock. It is held
for one page at a time, never while a page is being read by OCR.
"""

from __future__ import annotations

import threading
from typing import Any

import numpy as np

PDFIUM = threading.RLock()


def page_picture(page: Any, scale: float) -> np.ndarray:
    """A pypdfium2 page rendered at ``scale`` (1.0 is 72 DPI). Call with :data:`PDFIUM`
    held: the bitmap is closed before this returns, not later by the garbage collector."""
    from app.engine.imageio import to_array

    bitmap = page.render(scale=scale)
    try:
        return to_array(bitmap.to_pil()).copy()  # its own memory, not the bitmap's
    finally:
        bitmap.close()
