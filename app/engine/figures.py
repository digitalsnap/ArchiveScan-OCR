"""Find logos, seals, banners and photos on a page so they can be copied into the Word file.

Runs on the geometry-corrected display image after OCR, using the OCR words:

1. Ink mask: dark pixels (Otsu, never lighter than the paper allows) plus clearly coloured
   pixels on colour scans. Specks are removed.
2. Confidently read words and ruled tables are blanked out, so ordinary text is not a picture.
3. What is left is merged into blobs. A blob is a picture when it is clearly taller than a
   line of text and at least about 0.3 inch on each side, has some ink in it, is not mostly
   faint words (ink under OCR word boxes), does not hold three or more lines of readable text
   (a table or boxed note), is not a ruled box around readable text with nothing else in it
   (a boxed note of a line or two), is not a band along the page edge, is not most of the
   page and is not mostly a heading bar that was already read as text.

Words whose centre falls inside a picture (usually junk read from a seal's lettering, or a
banner's own text) are dropped from the text: the picture already carries them.
"""

from __future__ import annotations

import itertools
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.engine.ocr.base import OcrWord
from app.engine.preprocess import to_gray
from app.engine.tables import TableRegion
from app.fsutil import atomic_path

DEFAULT_DPI = 300
MIN_SIDE_INCH = 0.3        # smallest picture side
PIECE_INCH = 0.1           # smaller ink pieces only count inside a bigger picture
TEXT_HEIGHT_FACTOR = 2.2   # a picture is at least this many text heights tall
MERGE_INCH = 0.05          # gap bridged when joining the parts of one picture
MAX_PAGE_SHARE = 0.6       # bigger blobs are the page itself, not a picture on it
MIN_INK_DENSITY = 0.04     # emptier boxes are frames or stray lines
MAX_WORD_COVER = 0.5       # blobs mostly under OCR word boxes are faint text
MAX_TEXT_LINES = 2         # more lines of readable text inside: a table, form or boxed note
TEXT_BAR_INK = 0.8         # blobs with this much of their ink on a heading bar read as text
CONFIDENT_WORD = 60.0      # words at or above this confidence are real text
EDGE_BAND_SHARE = 0.8      # blobs along an edge covering this much of it are scan borders
FRAME_INCH = 0.03          # a ruled box's walls: ink this close to the blob's edge
FRAME_INSIDE = 0.25        # ink a ruled box allows inside its walls, in squared text heights
TALL_SIGN = 3.0            # signs only, this many text heights tall: a logo, not text
PAPER_MARGIN = 35          # ink must be at least this much darker than the paper
COLOUR_SATURATION = 70     # HSV saturation (0-255) that counts as coloured ink
PAPER_SATURATION = 40      # paper more saturated than this is coloured paper: ignore colour
BACKGROUND_MARGIN = 22     # crop pixels this close to the paper level become white
JPEG_PIXELS = 1_500_000    # colour pictures bigger than this are saved as JPEG


@dataclass(frozen=True)
class Figure:
    """A picture's box on the display image, in pixels."""

    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        """Right edge (exclusive)."""
        return self.left + self.width

    @property
    def bottom(self) -> int:
        """Bottom edge (exclusive)."""
        return self.top + self.height

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        """(left, top, right, bottom)."""
        return (self.left, self.top, self.right, self.bottom)

    @property
    def center(self) -> tuple[float, float]:
        """Centre point (x, y)."""
        return (self.left + self.width / 2, self.top + self.height / 2)

    def covers(self, word: OcrWord) -> bool:
        """True when the word's centre is inside, or most of the word is."""
        cx, cy = word.center
        if self.left <= cx < self.right and self.top <= cy < self.bottom:
            return True
        ix = max(0, min(self.right, word.right) - max(self.left, word.left))
        iy = max(0, min(self.bottom, word.bottom) - max(self.top, word.top))
        return ix * iy > 0.5 * max(1, word.width * word.height)


def _is_readable(word: OcrWord) -> bool:
    return word.conf >= CONFIDENT_WORD and any(c.isalnum() for c in word.text)


def text_height(words: Sequence[OcrWord], dpi: int) -> float:
    """Median height of confidently read words (about 0.12 inch when there are too few)."""
    heights = [w.height for w in words if _is_readable(w)]
    if len(heights) >= 3:
        return float(statistics.median(heights))
    return dpi * 0.12


def ink_mask(image: np.ndarray) -> np.ndarray:
    """255 where there is ink: dark pixels, plus coloured pixels on white or cream paper."""
    gray = to_gray(image)
    smooth = cv2.medianBlur(gray, 5)
    otsu, _ = cv2.threshold(smooth, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    paper = float(np.median(smooth))
    limit = min(otsu, paper - PAPER_MARGIN)
    # "<=": on pure black-and-white scans Otsu's threshold equals the ink value itself
    mask = np.where(smooth <= limit, 255, 0).astype(np.uint8)
    if image.ndim == 3:
        hsv = cv2.cvtColor(np.ascontiguousarray(image[..., :3]), cv2.COLOR_RGB2HSV)
        saturation = cv2.medianBlur(hsv[..., 1], 5)
        if float(np.median(saturation)) < PAPER_SATURATION:
            mask[(saturation >= COLOUR_SATURATION) & (hsv[..., 2] >= 40)] = 255
    return mask


def _remove_specks(mask: np.ndarray, max_area: int) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        return mask
    small = stats[:, cv2.CC_STAT_AREA] < max_area
    small[0] = False
    out = mask.copy()
    out[small[labels]] = 0
    return out


def _clip(box: tuple[int, int, int, int], width: int, height: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = box
    return max(0, x0), max(0, y0), min(width, x1), min(height, y1)


def _merge_overlapping(boxes: list[list[int]]) -> list[list[int]]:
    """Union boxes that overlap until none do."""
    merged = True
    while merged:
        merged = False
        out: list[list[int]] = []
        for box in boxes:
            for other in out:
                if box[0] < other[2] and other[0] < box[2] and box[1] < other[3] \
                        and other[1] < box[3]:
                    other[:] = [min(box[0], other[0]), min(box[1], other[1]),
                                max(box[2], other[2]), max(box[3], other[3])]
                    merged = True
                    break
            else:
                out.append(list(box))
        boxes = out
    return boxes


def _text_lines(words: list[OcrWord], unit: float) -> int:
    """How many separate lines the words sit on (clustered by vertical centre)."""
    centres = sorted(w.center[1] for w in words)
    if not centres:
        return 0
    lines = 1
    for before, after in itertools.pairwise(centres):
        if after - before > 0.6 * unit:
            lines += 1
    return lines


def detect_figures(image: np.ndarray, words: Sequence[OcrWord],
                   tables: Sequence[TableRegion] = (), dpi: int | None = None,
                   text_boxes: Sequence[tuple[int, int, int, int]] = ()) -> list[Figure]:
    """Boxes of the pictures on a page (logos, seals, banners, photos), top to bottom.

    ``text_boxes`` (x, y, width, height) were already read as text, such as headings on
    dark bars: a blob that is mostly one of them is not a picture.
    """
    dpi = dpi or DEFAULT_DPI
    height, width = image.shape[:2]
    scale = dpi / DEFAULT_DPI
    unit = text_height(words, dpi)
    mask = _remove_specks(ink_mask(image), max(12, round(30 * scale * scale)))
    # for telling a ruled box around text: signs read surely (| [ ], often walls) stay in
    not_words = mask.copy()

    covered = np.zeros((height, width), dtype=bool)  # under text-sized word boxes
    pad = max(2, round(3 * scale))
    for word in words:
        x0, y0, x1, y1 = _clip((word.left, word.top, word.right, word.bottom), width, height)
        if word.height <= 2 * unit:
            covered[y0:y1, x0:x1] = True
        if word.conf >= CONFIDENT_WORD:
            px0, py0, px1, py1 = _clip((x0 - pad, y0 - pad, x1 + pad, y1 + pad), width, height)
            mask[py0:py1, px0:px1] = 0
            if _is_readable(word):
                not_words[py0:py1, px0:px1] = 0
    for table in tables:
        x0, y0, x1, y1 = _clip((table.left - pad, table.top - pad, table.left + table.width + pad,
                                table.top + table.height + pad), width, height)
        mask[y0:y1, x0:x1] = 0
        not_words[y0:y1, x0:x1] = 0
    on_text = np.zeros((height, width), dtype=bool)  # heading bars already read as text
    for left, top, w, h in text_boxes:
        x0, y0, x1, y1 = _clip((left - pad, top - pad, left + w + pad, top + h + pad),
                               width, height)
        on_text[y0:y1, x0:x1] = True

    k = max(3, round(dpi * MERGE_INCH)) | 1
    joined = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    piece = round(dpi * PIECE_INCH)
    boxes = [[int(x), int(y), int(x + w), int(y + h)] for x, y, w, h, _ in stats[1:count]
             if w >= piece and h >= piece]

    min_width = round(dpi * MIN_SIDE_INCH)
    min_height = max(min_width, round(TEXT_HEIGHT_FACTOR * unit))
    readable = [w for w in words if _is_readable(w)]
    figures: list[Figure] = []
    for x0, y0, x1, y1 in _merge_overlapping(boxes):
        w, h = x1 - x0, y1 - y0
        if w < min_width or h < min_height or w * h > MAX_PAGE_SHARE * width * height:
            continue
        if _is_edge_band(x0, y0, x1, y1, width, height):
            continue
        ink = mask[y0:y1, x0:x1] > 0
        ink_pixels = int(ink.sum())
        if ink_pixels < MIN_INK_DENSITY * w * h:
            continue
        if int((ink & covered[y0:y1, x0:x1]).sum()) > MAX_WORD_COVER * ink_pixels:
            continue
        if int((ink & on_text[y0:y1, x0:x1]).sum()) >= TEXT_BAR_INK * ink_pixels:
            continue
        box = Figure(x0, y0, w, h)
        inside = [word for word in readable if box.covers(word)]
        if _text_lines(inside, unit) > MAX_TEXT_LINES:
            continue
        if inside and _is_frame(not_words[y0:y1, x0:x1] > 0, k // 2 + round(dpi * FRAME_INCH),
                                FRAME_INSIDE * unit * unit):
            continue  # a ruled box around a line or two of text: a boxed note, not a picture
        figures.append(box)
    return sorted(figures, key=lambda f: (f.top, f.left))


def _is_frame(ink: np.ndarray, walls: int, allowed: float) -> bool:
    """Ink only along the edges of its box (``walls`` pixels deep): a ruled box, empty inside.

    The readable words were blanked out of ``ink`` before, so a box around them is empty
    inside (up to ``allowed`` pixels of specks); a filled banner, a logo, a seal or a row of
    boxes (its inner walls read as ``|``) has ink across its middle.
    """
    height, width = ink.shape
    if height <= 2 * walls or width <= 2 * walls:
        return False
    return int(ink[walls:height - walls, walls:width - walls].sum()) <= allowed


def _is_edge_band(x0: int, y0: int, x1: int, y1: int, width: int, height: int) -> bool:
    """A blob hugging a page edge along most of its length (scanner shadow or lid)."""
    if (x0 <= 0 or x1 >= width) and (y1 - y0) >= EDGE_BAND_SHARE * height:
        return True
    return (y0 <= 0 or y1 >= height) and (x1 - x0) >= EDGE_BAND_SHARE * width


def drop_covered_words(words: Sequence[OcrWord], figures: Sequence[Figure]) -> list[OcrWord]:
    """Words that are not part of a picture."""
    return [w for w in words if not any(f.covers(w) for f in figures)]


def drop_tall_signs(words: Sequence[OcrWord], dpi: int | None = None) -> list[OcrWord]:
    """Words without the "words" of signs only that are far taller than the page's text.

    Such a reading is a logo or an ornament read as signs (a ring-shaped logo on a banner
    read as "@,"), not text: the page picture keeps it as printed.
    """
    limit = TALL_SIGN * text_height(words, dpi or DEFAULT_DPI)
    return [w for w in words if w.height <= limit or any(ch.isalnum() for ch in w.text)]


def crop_figure(image: np.ndarray, figure: Figure) -> np.ndarray:
    """The picture cut from the page, with the paper around it turned plain white."""
    crop = image[figure.top:figure.bottom, figure.left:figure.right].copy()
    gray = to_gray(crop)
    frame = np.concatenate([gray[:3].ravel(), gray[-3:].ravel(),
                            gray[:, :3].ravel(), gray[:, -3:].ravel()])
    paper = float(np.median(frame)) if frame.size else 255.0
    if paper < 160:  # the picture reaches its own edge: there is no paper to clean
        return crop
    background = gray >= paper - BACKGROUND_MARGIN
    if crop.ndim == 3:
        hsv = cv2.cvtColor(np.ascontiguousarray(crop[..., :3]), cv2.COLOR_RGB2HSV)
        background &= hsv[..., 1] < COLOUR_SATURATION
    crop[background] = 255
    return crop


def save_picture(image: np.ndarray, stem: Path, dpi: int | None = None) -> Path:
    """Save a cut-out picture: PNG (sharp logos), or JPEG for large colour photos."""
    resolution = (dpi or DEFAULT_DPI, dpi or DEFAULT_DPI)
    pil = Image.fromarray(image)
    if image.ndim == 3 and image.shape[0] * image.shape[1] > JPEG_PIXELS:
        path = stem.with_suffix(".jpg")
        with atomic_path(path) as tmp:
            pil.save(tmp, format="JPEG", quality=90, dpi=resolution)
        return path
    path = stem.with_suffix(".png")
    with atomic_path(path) as tmp:
        pil.save(tmp, format="PNG", dpi=resolution)
    return path
