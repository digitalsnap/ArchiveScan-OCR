"""Synthetic blank forms and phone photos of them, for the paper and form tests.

Everything is drawn here: invented labels, dotted fill-in lines, a white heading on a dark
bar, then the page "photographed" at an angle on a wire-rack or dark-table background with
uneven light. No real scans are used.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

FONT_DIRS = (Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype/dejavu"),
             Path("/usr/share/fonts/truetype/liberation"), Path("/Library/Fonts"))
FONTS = {False: ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"),
         True: ("arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf")}

ROWS = (("GIVEN NAME", "SURNAME"), ("PRESENT ADDRESS", "TEL. NOS."),
        ("DATE OF BIRTH", "PLACE OF BIRTH"), ("CIVIL STATUS", "OCCUPATION"),
        ("NAME OF FATHER", "OCCUPATION"), ("NAME OF MOTHER", "OCCUPATION"),
        ("ELEMENTARY", "YEAR"), ("HIGH SCHOOL", "YEAR"), ("COLLEGE", "YEAR"))
HEADING = "PERSONAL DATA"
FOOTER = "I hereby certify that the facts above are true and complete."


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """A sans-serif font, or skip the test when the computer has none."""
    for name in FONTS[bold]:
        for folder in FONT_DIRS:
            if (folder / name).is_file():
                return ImageFont.truetype(str(folder / name), size)
    pytest.skip("no sans-serif TrueType font installed")


@dataclass
class Form:
    """A rendered page with where its parts are."""

    image: np.ndarray                          # uint8 grayscale, white paper
    dpi: int
    leaders: list[tuple[int, int, int, int]]   # (x0, y0, x1, y1) of each dotted line
    labels: list[tuple[int, int, int, int]]    # boxes of the label text
    bar: tuple[int, int, int, int]             # the dark heading bar
    letters: np.ndarray                        # bool, the white letters inside the bar


def dotted(draw: ImageDraw.ImageDraw, x0: int, x1: int, y: int, dpi: int) -> None:
    """A row of round dots, about 0.4 mm across and 1.3 mm apart."""
    r = max(1, round(dpi * 0.008))
    step = max(3, round(dpi * 0.05))
    for x in range(x0, x1, step):
        draw.ellipse((x - r, y - r, x + r, y + r), fill=0)


def render_form(dpi: int = 200, full_width_bar: bool = False) -> Form:
    """A blank Letter-size bio-data style form."""
    w, h = round(8.5 * dpi), round(11 * dpi)
    page = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(page)
    margin = round(0.75 * dpi)
    label_font = font(round(dpi * 0.13))
    heading_font = font(round(dpi * 0.2), bold=True)

    bar_h = round(dpi * 0.36)
    bar_w = w - 2 * margin if full_width_bar else round(dpi * 3.2)
    bar = (margin, margin, margin + bar_w, margin + bar_h)
    draw.rounded_rectangle(bar, radius=round(dpi * 0.06), fill=40)
    letters_img = Image.new("L", (w, h), 0)
    tx, ty = margin + round(dpi * 0.15), margin + round(dpi * 0.07)
    draw.text((tx, ty), HEADING, fill=255, font=heading_font)
    ImageDraw.Draw(letters_img).text((tx, ty), HEADING, fill=255, font=heading_font)

    leaders: list[tuple[int, int, int, int]] = []
    labels: list[tuple[int, int, int, int]] = []
    y = margin + bar_h + round(dpi * 0.35)
    half = w // 2
    for left, right in ROWS:
        for text, x, end in ((left, margin, half - round(dpi * 0.1)), (right, half, w - margin)):
            box = draw.textbbox((x, y), text, font=label_font)
            draw.text((x, y), text, fill=0, font=label_font)
            labels.append(box)
            start = box[2] + round(dpi * 0.08)
            base = box[3]
            dotted(draw, start, end, base, dpi)
            leaders.append((start, base - round(dpi * 0.03), end, base + round(dpi * 0.03)))
        y += round(dpi * 0.42)
    y += round(dpi * 0.3)
    box = draw.textbbox((margin, y), FOOTER, font=label_font)
    draw.text((margin, y), FOOTER, fill=0, font=label_font)
    labels.append(box)
    return Form(np.asarray(page).copy(), dpi, leaders, labels, bar,
                np.asarray(letters_img) > 128)


@dataclass
class Photo:
    """A phone photo of a page, and where the page's corners landed in it."""

    image: np.ndarray        # uint8 RGB
    corners: np.ndarray      # 4x2 float32: top-left, top-right, bottom-right, bottom-left


def background(width: int, height: int, kind: str, rng: np.random.Generator) -> np.ndarray:
    """A wire rack (thin bright bars on dark) or a dark wooden table."""
    if kind == "rack":
        out = np.full((height, width), 70, np.uint8)
        step = max(8, width // 40)
        for x in range(0, width, step):
            cv2.line(out, (x, 0), (x + step // 2, height), 200, max(2, step // 6))
        for y in range(0, height, step * 3):
            cv2.line(out, (0, y), (width, y), 210, max(2, step // 5))
    else:
        grain = rng.normal(0, 1, (height, 1)).repeat(width, axis=1)
        out = np.clip(85 + 12 * cv2.GaussianBlur(grain, (0, 0), 3), 0, 255).astype(np.uint8)
    return cv2.cvtColor(out, cv2.COLOR_GRAY2RGB)


def photograph(page: np.ndarray, corners: list[tuple[float, float]], size: tuple[int, int],
               kind: str = "rack", seed: int = 1) -> Photo:
    """The page warped onto a background so its corners land at ``corners``."""
    rng = np.random.default_rng(seed)
    w, h = size
    ph, pw = page.shape[:2]
    source = np.array([[0, 0], [pw - 1, 0], [pw - 1, ph - 1], [0, ph - 1]], np.float32)
    target = np.array(corners, np.float32)
    matrix = cv2.getPerspectiveTransform(source, target)
    paper = cv2.cvtColor(page, cv2.COLOR_GRAY2RGB) if page.ndim == 2 else page
    warped = cv2.warpPerspective(paper, matrix, (w, h), flags=cv2.INTER_AREA)
    inside = cv2.warpPerspective(np.full((ph, pw), 255, np.uint8), matrix, (w, h)) > 128
    out = background(w, h, kind, rng)
    out[inside] = warped[inside]
    # light falls off towards one corner, as under a desk lamp, and the paper is off-white
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    light = 0.95 - 0.3 * (xs / w) * (ys / h)
    out = np.clip(out.astype(np.float32) * light[..., None] * 0.85, 0, 255)
    out = cv2.GaussianBlur(out, (0, 0), 0.8)
    out = np.clip(out + rng.normal(0, 2.5, out.shape), 0, 255).astype(np.uint8)
    return Photo(out, target)


def tilted_corners(width: int, height: int, margin: float = 0.08) -> list[tuple[float, float]]:
    """Corners of a page photographed a little from below and turned slightly."""
    mx, my = margin * width, margin * height
    return [(mx + 0.03 * width, my), (width - mx, my + 0.02 * height),
            (width - mx - 0.01 * width, height - my),
            (mx - 0.02 * width, height - my - 0.01 * height)]
