"""Blank pages (the backs of two-sided scans) are found and not read."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageOps

from app.engine import imageio
from app.engine.blank import is_blank
from app.engine.pipeline import PipelineOptions, process_page
from tests.fakes import FakeEngine
from tests.form_photo import font

SIZE = (2550, 3300)  # Letter at 300 dpi
MM = 300 / 25.4


def _paper(shade: int = 250) -> Image.Image:
    return Image.new("L", SIZE, shade)


def _specks(page: Image.Image) -> Image.Image:
    rng = np.random.default_rng(7)
    pixels = np.array(page)
    for y, x in zip(rng.integers(0, SIZE[1], 400), rng.integers(0, SIZE[0], 400), strict=True):
        pixels[y:y + 2, x:x + 2] = 40  # dust: 0.2 mm
    return Image.fromarray(pixels)


def _show_through() -> Image.Image:
    """The print on the other side, seen through thin paper: mirrored and faint."""
    back = _paper(255)
    draw = ImageDraw.Draw(back)
    for row in range(30):
        draw.text((300, 300 + row * 90), "Republika ng Pilipinas, Lalawigan ng Leyte",
                  font=font(40), fill=0)
    faint = np.array(ImageOps.mirror(back), dtype=np.float32)
    return Image.fromarray((235 + (faint / 255) * 15).astype(np.uint8))  # 235..250


def _edges() -> Image.Image:
    page = _paper()
    draw = ImageDraw.Draw(page)
    draw.rectangle((0, 0, 40, SIZE[1]), fill=20)                  # scanner edge shadow
    draw.rectangle((0, SIZE[1] - 45, SIZE[0], SIZE[1]), fill=60)  # and along the bottom
    return page


def _holes(page: Image.Image | None = None, shade: int = 30, size: float = 6.0,
           shape: str = "disc", top: bool = False, at: float = 12.0) -> Image.Image:
    """Filing holes ``at`` mm from the left edge (or along the top), dark when something
    dark was behind the page, grey under a grey lid."""
    page = page or _paper()
    draw = ImageDraw.Draw(page)
    r = size / 2 * MM
    if top:  # three holes along the top: a page filed sideways
        centres = [(SIZE[0] / 2 + d * 108 * MM, at * MM) for d in (-1, 0, 1)]
    else:    # two holes 80 mm apart
        centres = [(at * MM, SIZE[1] / 2 + d * 40 * MM) for d in (-1, 1)]
    for x, y in centres:
        (draw.ellipse if shape == "disc" else draw.rectangle)((x - r, y - r, x + r, y + r),
                                                             fill=shade)
    return page


def _with(text: str | None = None, signature: bool = False, top: int = 3000) -> Image.Image:
    page = _paper()
    draw = ImageDraw.Draw(page)
    if text:
        draw.text((1220, top), text, font=font(36), fill=0)
    if signature:
        draw.line([(900, 1600), (1000, 1550), (1080, 1640), (1200, 1580), (1300, 1620)],
                  fill=10, width=5)
    return page


@pytest.mark.parametrize("page", [_paper(), _paper(205), _specks(_paper()), _show_through(),
                                  _edges(), _holes(), _holes(shade=150), _holes(top=True),
                                  _holes(size=8), _holes(_edges(), at=20)],
                         ids=["white", "grey paper", "specks", "show-through", "edges",
                              "punch holes", "grey punch holes", "holes along the top",
                              "8 mm holes", "holes and edge shadow"])
def test_empty_pages_are_blank(page: Image.Image) -> None:
    assert is_blank(np.asarray(page), 300)


@pytest.mark.parametrize("page", [_with("2"), _with(signature=True),
                                  _with("Received: 5 March 2026"), _with("TOP", top=100),
                                  _holes(_with("2")), _holes(at=120), _holes(size=3),
                                  _holes(shape="square"), _holes(size=15)],
                         ids=["page number", "signature", "short note", "near the edge",
                              "page number and holes", "round blot mid-page", "3 mm dots",
                              "filled squares", "15 mm discs"])
def test_a_page_with_anything_on_it_is_not_blank(page: Image.Image) -> None:
    assert not is_blank(np.asarray(page), 300)


def test_the_reader_skips_a_blank_page_unless_told_not_to() -> None:
    engine = FakeEngine()
    blank = imageio.PageImage(np.asarray(_specks(_paper()).convert("RGB")), 300, 0)
    result = process_page(blank, engine, PipelineOptions())
    assert result.blank and "blank" in result.steps
    assert result.ocr.words == [] and engine.calls == 0
    height, width = result.display_image.shape[:2]  # the page itself is kept
    assert abs(height - SIZE[1]) < 20 and abs(width - SIZE[0]) < 20

    read = process_page(blank, engine, PipelineOptions(skip_blank=False))
    assert not read.blank and engine.calls == 1


def test_the_back_of_a_punched_page_is_skipped() -> None:
    engine = FakeEngine()
    back = imageio.PageImage(np.asarray(_holes(_specks(_paper())).convert("RGB")), 300, 0)
    result = process_page(back, engine, PipelineOptions())  # straightened, cropped as usual
    assert result.blank and engine.calls == 0
