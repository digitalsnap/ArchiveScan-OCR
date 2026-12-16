"""Fit a standard Windows font to a line of print, for the mirror copy.

A line is redrawn in the standard font that matches it best: the line's text is measured
in each font (Pillow, from the font files Word itself uses) against the print on the page.
The size comes from the height of the print, the place from where its letters start and
sit, bold from how dark the strokes are, and character spacing makes the line end where
the printed line ends. ``likeness`` compares the shapes: the page's font family is the one
whose letters look most like the print (serif or not, typewriter or not), and a reading
whose letters do not look like the print at all is not drawn over it.

Word puts a text box's first baseline a fixed share of the font size below the box's top
(``WORD_BASE``). These shares were measured by exporting text boxes from Word to PDF and
reading where each letter landed (single line spacing, no inner margins).
"""

from __future__ import annotations

import math
import os
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
# family: (regular file, bold file, baseline below the text box top as a share of the size)
FONTS: dict[str, tuple[str, str, float]] = {
    "Arial": ("arial.ttf", "arialbd.ttf", 0.945),
    "Calibri": ("calibri.ttf", "calibrib.ttf", 0.951),
    "Segoe UI": ("segoeui.ttf", "segoeuib.ttf", 1.080),
    "Tahoma": ("tahoma.ttf", "tahomabd.ttf", 1.012),
    "Verdana": ("verdana.ttf", "verdanab.ttf", 1.008),
    "Trebuchet MS": ("trebuc.ttf", "trebucbd.ttf", 0.948),
    "Times New Roman": ("times.ttf", "timesbd.ttf", 0.948),
    "Georgia": ("georgia.ttf", "georgiab.ttf", 0.923),
    "Courier New": ("cour.ttf", "courbd.ttf", 0.848),
}
DEFAULT_FAMILY = "Arial"
# names in PDFs for the families above (lower case, without spaces, dashes or commas)
ALIASES = {"helvetica": "Arial", "arial": "Arial", "arialmt": "Arial", "liberationsans": "Arial",
           "arimo": "Arial", "times": "Times New Roman", "timesroman": "Times New Roman",
           "timesnewroman": "Times New Roman", "timesnewromanpsmt": "Times New Roman",
           "liberationserif": "Times New Roman", "tinos": "Times New Roman",
           "courier": "Courier New", "couriernew": "Courier New", "couriernewpsmt": "Courier New",
           "calibri": "Calibri", "carlito": "Calibri", "segoeui": "Segoe UI",
           "tahoma": "Tahoma", "verdana": "Verdana", "trebuchetms": "Trebuchet MS",
           "georgia": "Georgia"}
REFERENCE = 200        # pixels: size the fonts are measured at
SIZE_STEP = 0.5        # points: Word sizes go in half points
SIZES = (4.0, 96.0)    # points: smallest and largest size drawn
SCALE_FROM = 0.15      # a width off by more than this share is made up by stretching letters
SPACING_MAX = 0.25     # character spacing at most this share of the size (either way)
MIN_SAMPLE = 4         # lines with fewer letters do not vote on the page's font
SHAPE_SIZE = 64        # pixels: size letters are drawn at to compare their shapes
SHAPE_BLUR = 0.07      # shapes are compared blurred over this share of their height


@dataclass(frozen=True)
class Fit:
    """How to draw one line: where (points on the page) and in what."""

    family: str
    bold: bool
    size: float          # points, in half points
    x: float             # points: the text box's left edge (the first letter's origin)
    baseline: float      # points from the top of the page
    width: float         # points: from the origin to the end of the last letter
    spacing: float       # points added after each character
    scale: int = 100     # per cent: letters stretched across


def installed() -> list[str]:
    """The families above whose font files are on this computer."""
    return [name for name, (regular, bold, _) in FONTS.items()
            if (FONT_DIR / regular).is_file() and (FONT_DIR / bold).is_file()]


@lru_cache(maxsize=64)
def face(family: str, bold: bool, size: int) -> ImageFont.FreeTypeFont:
    """The font file of ``family`` at ``size`` pixels."""
    regular, heavy, _ = FONTS[family]
    return ImageFont.truetype(str(FONT_DIR / (heavy if bold else regular)), size)


@lru_cache(maxsize=4096)
def _box(text: str, family: str, bold: bool) -> tuple[float, float, float, float]:
    """The ink box of ``text`` at 1 point, relative to the origin on the baseline (the
    letters themselves: Pillow's own text box starts at the origin and ends at the advance)."""
    mask, (x, y) = face(family, bold, REFERENCE).getmask2(text, mode="L", anchor="ls")
    ink = mask.getbbox()
    if not ink:
        return 0.0, 0.0, 0.0, 0.0
    return ((x + ink[0]) / REFERENCE, (y + ink[1]) / REFERENCE, (x + ink[2]) / REFERENCE,
            (y + ink[3]) / REFERENCE)


def aspect(text: str, family: str = DEFAULT_FAMILY) -> float:
    """How many times taller than wide ``text`` is when printed across the page."""
    left, top, right, bottom = _box(text, family, False)
    return (bottom - top) / (right - left) if right > left else math.inf


def ink_box(text: str, family: str = DEFAULT_FAMILY, bold: bool = False
            ) -> tuple[float, float, float, float]:
    """Where the letters of ``text`` lie at 1 point: (left, top, right, bottom) from the
    origin on the baseline (top negative, above it)."""
    return _box(text, family, bold)


@lru_cache(maxsize=2048)  # one page needs about 1,100; fewer than that and it is all redone
def _drawn(text: str, family: str, bold: bool) -> np.ndarray | None:
    """``text`` drawn white on black, cut to its letters, 0 to 255. Kept as bytes and as a
    copy of the letters only: with decimals and the whole canvas, the words of a few records
    held half a gigabyte."""
    font = face(family, bold, SHAPE_SIZE)
    left, top, right, bottom = font.getbbox(text)
    canvas = Image.new("L", (right - left + 8, bottom - top + 8), 0)
    ImageDraw.Draw(canvas).text((4 - left, 4 - top), text, fill=255, font=font)
    drawn = np.asarray(canvas)
    ys, xs = np.nonzero(drawn > 127)
    if not len(xs):
        return None
    return drawn[ys.min():ys.max() + 1, xs.min():xs.max() + 1].copy()


def likeness(text: str, printed: np.ndarray, family: str, blur: float = 0.0) -> float | None:
    """How much ``text`` drawn in ``family`` (regular or bold, the closer) looks like the
    print: ``printed`` is how much of the print each pixel holds (0 to 1), cut to its
    letters; ``blur``, pixels the print is blurred over. Both are stretched to the same box
    and blurred alike, and the result is their correlation, from -1 to 1: a near font
    scores high (0.8 and up for a word read right), another text, or an icon or a picture
    read as letters, low. None when there is nothing to compare."""
    height, width = printed.shape[:2]
    if height < 4 or width < 2 or not text.strip():
        return None
    sigma = max(1.0, SHAPE_BLUR * height, blur)
    ink = cv2.GaussianBlur(printed.astype(np.float32), (0, 0), sigma).ravel()
    if ink.std() == 0:
        return None
    best = None
    for bold in (False, True):
        drawn = _drawn(text, family, bold)
        if drawn is None:
            continue
        drawn = drawn.astype(np.float32) / 255
        drawn = cv2.GaussianBlur(cv2.resize(drawn, (width, height), interpolation=cv2.INTER_AREA),
                                 (0, 0), sigma).ravel()
        if drawn.std() == 0:
            continue
        score = float(np.corrcoef(ink, drawn)[0, 1])
        best = score if best is None else max(best, score)
    return best


def word_base(family: str) -> float:
    """Where Word puts the baseline in a text box, as a share of the font size."""
    return FONTS.get(family, FONTS[DEFAULT_FAMILY])[2]


def family_of(pdf_font: str) -> str | None:
    """The standard family for a font named in a PDF, when it is one of them."""
    name = pdf_font.rsplit("+", 1)[-1]
    for cut in ("-", ","):
        name = name.split(cut, 1)[0]
    key = "".join(ch for ch in name.lower() if ch.isalnum())
    if key in ALIASES:
        return ALIASES[key]
    for alias, family in sorted(ALIASES.items(), key=lambda kv: -len(kv[0])):
        if key.startswith(alias):
            return family
    return None


def _round_size(size: float) -> float:
    return min(SIZES[1], max(SIZES[0], round(size / SIZE_STEP) * SIZE_STEP))


def _letters(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def width_error(text: str, ink: tuple[float, float, float, float], family: str,
                bold: bool) -> float:
    """How far apart the line's width and the font's are once the heights agree (log ratio)."""
    left, top, right, bottom = _box(text, family, bold)
    tall, wide = bottom - top, right - left
    if tall <= 0 or wide <= 0 or ink[3] <= ink[1] or ink[2] <= ink[0]:
        return math.inf
    size = (ink[3] - ink[1]) / tall
    return abs(math.log(wide * size / (ink[2] - ink[0])))


def choose_family(samples: Sequence[tuple[str, tuple[float, float, float, float]]],
                  families: Sequence[str] | None = None) -> str:
    """The family whose letters are as wide as the page's, over all its lines.

    ``samples``: each line's text and its ink box (x0, y0, x1, y1) in any one unit."""
    families = list(families or installed()) or [DEFAULT_FAMILY]
    best, best_cost = families[0], math.inf
    for family in families:
        cost = 0.0
        for text, ink in samples:
            letters = _letters(text)
            if letters < MIN_SAMPLE:
                continue
            error = min(width_error(text, ink, family, bold) for bold in (False, True))
            cost += letters * min(error, 1.0)
        if cost < best_cost:
            best, best_cost = family, cost
    return best


def stroke(mask: np.ndarray) -> float:
    """How thick the strokes of the letters in ``mask`` are, in pixels (twice the ink's area
    over the length of its outlines)."""
    import cv2

    ink = mask.astype(np.uint8)
    area = float(ink.sum())
    if area <= 0:
        return 0.0
    contours, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    outline = sum(cv2.arcLength(c, True) for c in contours)
    return 2.0 * area / max(outline, 1.0)


def drawn_stroke(text: str, family: str, bold: bool, size: float) -> float:
    """:func:`stroke` of ``text`` drawn at ``size`` pixels."""
    font = face(family, bold, max(4, round(size)))
    x0, y0, x1, y1 = font.getbbox(text, anchor="ls")
    if x1 <= x0 or y1 <= y0:
        return 0.0
    canvas = Image.new("L", (x1 - x0 + 4, y1 - y0 + 4), 0)
    ImageDraw.Draw(canvas).text((2 - x0, 2 - y0), text, font=font, fill=255, anchor="ls")
    return stroke(np.asarray(canvas) >= 115)


def is_bold(text: str, family: str, measured: float, size: float) -> bool:
    """Bold when the print's strokes (``measured``, see :func:`stroke`) are nearer the bold
    letters' thickness than the regular ones', both drawn at ``size`` pixels."""
    regular = drawn_stroke(text, family, False, size)
    bold = drawn_stroke(text, family, True, size)
    if measured <= 0 or regular <= 0 or bold <= 0:
        return False
    return abs(math.log(measured / bold)) < abs(math.log(measured / regular))


def estimate(text: str, ink: tuple[float, float, float, float], family: str,
             bold: bool = False) -> tuple[float, float] | None:
    """The size and baseline of ``text`` printed with the ink box ``ink`` (both in the ink
    box's unit), or None when the text has no ink to measure."""
    _, top, _, bottom = _box(text, family, bold)
    if bottom - top <= 0 or ink[3] <= ink[1]:
        return None
    size = (ink[3] - ink[1]) / (bottom - top)
    return size, ink[3] - bottom * size


def size_across(text: str, ink: tuple[float, float, float, float], family: str,
                bold: bool = False) -> float | None:
    """The size of ``text`` printed as wide as the ink box ``ink``, or None."""
    left, _, right, _ = _box(text, family, bold)
    if right <= left or ink[2] <= ink[0]:
        return None
    return (ink[2] - ink[0]) / (right - left)


def fit(text: str, ink: tuple[float, float, float, float], family: str, bold: bool,
        size: float | None = None, baseline: float | None = None) -> Fit:
    """Place ``text`` over print whose ink box is ``ink`` (points on the page).

    ``size`` and ``baseline`` (points) are used as given when known (a PDF's own text);
    otherwise they come from the print's height."""
    left, top, right, bottom = _box(text, family, bold)
    if size is None:
        tall = bottom - top
        size = (ink[3] - ink[1]) / tall if tall > 0 else ink[3] - ink[1]
    size = _round_size(size)
    if baseline is None:
        baseline = ink[3] - bottom * size
    drawn = (right - left) * size
    want = ink[2] - ink[0]
    scale = 100
    if drawn > 0 and want > 0 and abs(want / drawn - 1) > SCALE_FROM:
        scale = round(100 * want / drawn)
        scale = min(200, max(50, scale))
        drawn *= scale / 100
    x = ink[0] - left * size * scale / 100
    gaps = max(1, len(text) - 1)
    spacing = (want - drawn) / gaps if want > 0 else 0.0
    spacing = max(-SPACING_MAX * size, min(SPACING_MAX * size, spacing))
    return Fit(family, bold, size, round(x, 2), round(baseline, 2),
               round(ink[2] - x, 2), round(spacing, 2), scale)
