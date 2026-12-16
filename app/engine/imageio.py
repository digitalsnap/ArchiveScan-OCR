"""Read scans (JPG, PNG, TIFF incl. multi-page, WebP, PDF) into page arrays without touching
the source.

Images are opened read-only through Pillow (OpenCV's imread cannot open non-ASCII paths on
Windows). PDF pages are rasterised with pypdfium2.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps, ImageSequence

from app.engine.ocr.base import OcrWord
from app.engine.pdfium import PDFIUM, page_picture
from app.fsutil import atomic_path

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}  # WebP: chat apps, web
PDF_EXTENSIONS = {".pdf"}
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | PDF_EXTENSIONS
MIN_RECOMMENDED_DPI = 250
PDF_RENDER_DPI = 300
LARGEST_PAGE = (12.5, 17.5)  # inches (short, long side); a little over A3

Image.MAX_IMAGE_PIXELS = 300_000_000  # large-format maps and plans are legitimate scans


class UnsupportedFileError(ValueError):
    """The file is not an image or PDF this app can read."""


@dataclass
class PageImage:
    """One page as a uint8 array (H, W) grayscale or (H, W, 3) RGB."""

    image: np.ndarray
    dpi: int | None
    source_index: int
    words: list[OcrWord] | None = None  # a PDF page's own text, in pixels of ``image``

    @property
    def low_dpi(self) -> bool:
        """True when the scan resolution is known and below the recommended minimum."""
        return self.dpi is not None and self.dpi < MIN_RECOMMENDED_DPI


@dataclass
class ScanInfo:
    """Cheap facts about a scan file, read without decoding every pixel."""

    path: Path
    pages: int
    dpi: int | None

    @property
    def low_dpi(self) -> bool:
        """True when the resolution is known and below the recommended minimum."""
        return self.dpi is not None and self.dpi < MIN_RECOMMENDED_DPI


def is_supported(path: Path) -> bool:
    """True for file extensions the importer accepts."""
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def image_dpi(img: Image.Image) -> int | None:
    """Horizontal DPI stored in the image, or None when missing/implausible.

    Cameras and phones write 72 or 96 DPI whatever they photograph, which would make a
    4000-pixel photo a page over 40 inches long. A DPI that makes the image larger than
    any paper an office scans (a little over A3) is such a placeholder and is ignored.
    """
    dpi = img.info.get("dpi")
    if not dpi:
        return None
    try:
        value = round(float(dpi[0]))
    except (TypeError, ValueError, IndexError):
        return None
    if not 30 <= value <= 4800:
        return None
    short, long_ = sorted(img.size)
    if short / value > LARGEST_PAGE[0] or long_ / value > LARGEST_PAGE[1]:
        return None
    return value


def to_array(img: Image.Image) -> np.ndarray:
    """Pillow image -> uint8 grayscale or RGB array (handles 1-bit, 16-bit, palette, alpha)."""
    if img.mode in ("I;16", "I;16B", "I;16L", "I"):
        arr = np.asarray(img, dtype=np.float32)
        peak = float(arr.max()) or 1.0
        return np.clip(arr * (255.0 / peak), 0, 255).astype(np.uint8)
    if img.mode in ("1", "L"):
        return np.asarray(img.convert("L"), dtype=np.uint8)
    if img.mode in ("RGBA", "LA", "P", "PA"):
        rgba = img.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        img = Image.alpha_composite(background, rgba)
    return np.asarray(img.convert("RGB"), dtype=np.uint8)


def scan_info(path: Path) -> ScanInfo:
    """Page count and DPI of a scan, for the import screen's warnings."""
    suffix = path.suffix.lower()
    if suffix in PDF_EXTENSIONS:
        with PDFIUM, _open_pdf(path) as pdf:
            return ScanInfo(path, len(pdf), PDF_RENDER_DPI)
    if suffix not in IMAGE_EXTENSIONS:
        raise UnsupportedFileError(path.name)
    try:
        with Image.open(path) as img:
            return ScanInfo(path, getattr(img, "n_frames", 1), image_dpi(img))
    except (OSError, ValueError) as exc:
        raise UnsupportedFileError(path.name) from exc


def iter_pages(path: Path) -> Iterator[PageImage]:
    """Yield each page of an image or PDF file in order."""
    suffix = path.suffix.lower()
    if suffix in PDF_EXTENSIONS:
        yield from _iter_pdf(path)
        return
    if suffix not in IMAGE_EXTENSIONS:
        raise UnsupportedFileError(path.name)
    try:
        with Image.open(path) as img:
            dpi = image_dpi(img)
            for index, frame in enumerate(ImageSequence.Iterator(img)):
                upright = ImageOps.exif_transpose(frame) if index == 0 else frame
                yield PageImage(to_array(upright), image_dpi(frame) or dpi, index)
    except (OSError, ValueError, SyntaxError) as exc:
        raise UnsupportedFileError(path.name) from exc


@contextlib.contextmanager
def _open_pdf(path: Path) -> Iterator[Any]:
    """The PDF at ``path``, closed afterwards. Call it with :data:`PDFIUM` held. Raises
    UnsupportedFileError when it is damaged, not really a PDF, or password-protected."""
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as exc:
        raise UnsupportedFileError(path.name) from exc
    try:
        yield pdf
    finally:
        pdf.close()


def _pdf_page(pdf: Any, index: int) -> PageImage:
    """Page ``index`` of an open PDF, rendered, with its own words when it carries text."""
    from app.engine.pdftext import safe_page_words

    page = pdf[index]
    try:
        image = page_picture(page, PDF_RENDER_DPI / 72)
        words = safe_page_words(page, (image.shape[1], image.shape[0]))
    finally:
        page.close()
    return PageImage(image, PDF_RENDER_DPI, index, words)


def _iter_pdf(path: Path) -> Iterator[PageImage]:
    """Each page in turn. The file is opened per page, so that the lock is never held while
    the caller works on a page."""
    with PDFIUM, _open_pdf(path) as pdf:
        count = len(pdf)
    for index in range(count):
        with PDFIUM, _open_pdf(path) as pdf:
            page = _pdf_page(pdf, index)
        yield page


def load_pages(path: Path) -> list[PageImage]:
    """All pages of a file as a list."""
    return list(iter_pages(path))


def load_page(path: Path, index: int) -> PageImage:
    """A single page of a file, decoding only that page."""
    suffix = path.suffix.lower()
    if suffix in PDF_EXTENSIONS:
        with PDFIUM, _open_pdf(path) as pdf:
            if not 0 <= index < len(pdf):
                raise IndexError(f"page {index} not found")
            return _pdf_page(pdf, index)
    if suffix not in IMAGE_EXTENSIONS:
        raise UnsupportedFileError(path.name)
    try:
        with Image.open(path) as img:
            dpi = image_dpi(img)
            img.seek(index)
            frame = ImageOps.exif_transpose(img) if index == 0 else img
            return PageImage(to_array(frame), image_dpi(img) or dpi, index)
    except EOFError as exc:
        raise IndexError(f"page {index} not found") from exc
    except (OSError, ValueError, SyntaxError) as exc:
        raise UnsupportedFileError(path.name) from exc


def page_preview(path: Path, index: int, max_side: int) -> np.ndarray:
    """A small picture of one page (longest side at most ``max_side``), for showing on
    screen. A JPEG is decoded at a reduced size and a PDF page rendered at one, so this is
    many times quicker and lighter than :func:`load_page`."""
    suffix = path.suffix.lower()
    if suffix in PDF_EXTENSIONS:
        with PDFIUM, _open_pdf(path) as pdf:
            if not 0 <= index < len(pdf):
                raise IndexError(f"page {index} not found")
            page = pdf[index]
            try:
                return page_picture(page, min(PDF_RENDER_DPI / 72,
                                              max_side / max(1.0, *page.get_size())))
            finally:
                page.close()
    if suffix not in IMAGE_EXTENSIONS:
        raise UnsupportedFileError(path.name)
    try:
        with Image.open(path) as img:
            img.seek(index)
            if img.format == "JPEG":
                img.draft("RGB", (max_side, max_side))
            upright = ImageOps.exif_transpose(img) if index == 0 else img
            if upright.mode in ("1", "P", "PA"):  # these cannot be shrunk smoothly
                upright = upright.convert("L" if upright.mode == "1" else "RGBA")
            upright.thumbnail((max_side, max_side), Image.Resampling.BOX)
            return to_array(upright)
    except EOFError as exc:
        raise IndexError(f"page {index} not found") from exc
    except (OSError, ValueError, SyntaxError) as exc:
        raise UnsupportedFileError(path.name) from exc


def read_image(path: Path) -> np.ndarray:
    """Read a stored working image (PNG) as an array."""
    with Image.open(path) as img:
        return to_array(img)


def save_display(image: np.ndarray, stem: Path, dpi: int | None = None) -> Path:
    """Save a review image: PNG for grayscale, JPEG (quality 90) for colour to save space."""
    if image.ndim == 2:
        path = stem.with_suffix(".png")
        save_png(image, path, dpi)
        return path
    path = stem.with_suffix(".jpg")
    with atomic_path(path) as tmp:
        Image.fromarray(image).save(tmp, format="JPEG", quality=90,
                                    dpi=(dpi, dpi) if dpi else (300, 300))
    return path


def save_png(image: np.ndarray, path: Path, dpi: int | None = None) -> None:
    """Write a page array as PNG atomically (temp file, then rename)."""
    pil = Image.fromarray(image)
    with atomic_path(path) as tmp:
        if dpi:
            pil.save(tmp, format="PNG", dpi=(dpi, dpi))
        else:
            pil.save(tmp, format="PNG")
