"""A made-up page with the usual faults of a scan, to show what the clean-up settings do.

The page is drawn here (no real record is used): a little tilted, faded and with specks.
Draw it and clean it on a background thread only.
"""

from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.engine.preprocess import PreprocessOptions, preprocess

SIZE = (1200, 760)    # pixels, at DPI
DPI = 200
TILT = 2.2            # degrees
STEPS = ("deskew", "denoise", "contrast", "threshold")  # what it can show
LINES = (("timesbd.ttf", 37, "REPUBLIC OF THE PHILIPPINES"),
         ("times.ttf", 33, "Office of the Municipal Mayor"),
         ("timesbd.ttf", 42, "EXECUTIVE ORDER NO. 14"),
         ("times.ttf", 34, "WHEREAS, the records of this office are kept"),
         ("times.ttf", 34, "for the use of the public and shall be read"),
         ("times.ttf", 34, "with care by the staff in charge of them."))


def _font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size)


@lru_cache(maxsize=1)
def sample_page() -> np.ndarray:
    """The page as a scanner might give it (grayscale). Do not change the array."""
    width, height = SIZE
    page = Image.new("L", SIZE, 255)
    draw = ImageDraw.Draw(page)
    y = 104
    for n, (font, size, text) in enumerate(LINES):
        face = _font(font, size)
        x = (width - draw.textlength(text, font=face)) / 2 if n < 3 else 200
        draw.text((x, y), text, fill=0, font=face)
        y += size + (50 if n == 2 else 25)
    paper = np.asarray(page, dtype=np.float32) / 255
    shade = np.linspace(172, 214, width, dtype=np.float32)[None, :]  # darker on one side
    faded = shade * (0.42 + 0.58 * paper)
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), TILT, 1.0)
    tilted = cv2.warpAffine(faded, matrix, SIZE, borderMode=cv2.BORDER_REPLICATE)
    rng = np.random.default_rng(7)
    for _ in range(380):
        spot = (int(rng.integers(0, width)), int(rng.integers(0, height)))
        cv2.circle(tilted, spot, int(rng.integers(0, 2)), float(rng.integers(50, 115)), -1)
    return np.clip(tilted + rng.normal(0, 3, tilted.shape), 0, 255).astype(np.uint8)


def cleaned(steps: frozenset[str]) -> np.ndarray:
    """The sample page after the chosen :data:`STEPS`, as it is given to text reading."""
    options = PreprocessOptions(auto_rotate=False, find_paper=False, crop_borders=False,
                                **{step: step in steps for step in STEPS})
    return preprocess(sample_page().copy(), options, dpi=DPI).ocr_image
