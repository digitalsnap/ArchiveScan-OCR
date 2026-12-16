"""Fitting a standard Windows font to a line of print, for the mirror copy."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.engine import fontfit

pytestmark = pytest.mark.skipif(
    not {"Arial", "Times New Roman", "Courier New"} <= set(fontfit.installed()),
    reason="the standard Windows fonts are not installed")

DPI = 300
PX = DPI / 72


def _print(text: str, family: str, bold: bool, size: float) -> tuple[np.ndarray, tuple]:
    """``text`` printed at ``size`` points with its origin at (40, 100) pixels: the ink mask
    and its ink box in points."""
    face = fontfit.face(family, bold, round(size * PX))
    canvas = Image.new("L", (40 + round(face.getlength(text)) + 40, 160), 0)
    ImageDraw.Draw(canvas).text((40, 100), text, font=face, fill=255, anchor="ls")
    mask = np.asarray(canvas) >= 115
    ys, xs = np.nonzero(mask)
    box = (xs.min() / PX, ys.min() / PX, (xs.max() + 1) / PX, (ys.max() + 1) / PX)
    return mask, box


def _amount(text: str, family: str, size: float) -> np.ndarray:
    """``text`` printed at ``size`` points: how much print each pixel holds (0 to 1), cut to
    its letters."""
    face = fontfit.face(family, False, round(size * PX))
    canvas = Image.new("L", (40 + round(face.getlength(text)) + 40, 160), 0)
    ImageDraw.Draw(canvas).text((40, 100), text, font=face, fill=255, anchor="ls")
    amount = np.asarray(canvas, np.float32) / 255
    ys, xs = np.nonzero(amount > 0.5)
    return amount[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def test_a_word_looks_like_its_print_in_its_font_and_not_like_another_word() -> None:
    printed = _amount("Account", "Arial", 10)
    right = fontfit.likeness("Account", printed, "Arial")
    assert right is not None and right > 0.9
    serif = fontfit.likeness("Account", printed, "Times New Roman")
    assert serif is not None and serif < right
    wrong = fontfit.likeness("Ga", printed, "Arial")  # the print read as another word
    assert wrong is not None and wrong < 0.6
    assert fontfit.likeness("Account", np.zeros((3, 40)), "Arial") is None  # too small
    assert fontfit.likeness("", printed, "Arial") is None


@pytest.mark.parametrize(("pdf_font", "family"), [
    ("ABCDEF+Helvetica-Bold", "Arial"), ("ArialMT", "Arial"), ("Arial,Bold", "Arial"),
    ("TimesNewRomanPS-BoldMT", "Times New Roman"), ("Times-Roman", "Times New Roman"),
    ("CourierNewPSMT", "Courier New"), ("Calibri-Light", "Calibri"),
    ("GlobeSans-Regular", None), ("", None)])
def test_fonts_named_in_a_pdf_map_to_a_standard_family(pdf_font: str,
                                                       family: str | None) -> None:
    assert fontfit.family_of(pdf_font) == family


@pytest.mark.parametrize("family", ["Arial", "Times New Roman", "Courier New"])
def test_the_page_font_is_the_one_whose_letters_are_as_wide(family: str) -> None:
    lines = ["Statement of Account", "Monthly Recurring Fee", "Previous Bill Amount",
             "Remaining Balance 2,100.50"]
    samples = [(text, _print(text, family, False, 9.0)[1]) for text in lines]
    assert fontfit.choose_family(samples, ["Arial", "Times New Roman", "Courier New"]
                                 ) == family


@pytest.mark.parametrize(("bold", "size"), [(False, 6.5), (False, 9.0), (True, 8.0),
                                            (True, 14.0)])
def test_a_line_is_fitted_to_its_print(bold: bool, size: float) -> None:
    text = "Php 1,250.00 Total Amount Due"
    mask, ink = _print(text, "Arial", bold, size)
    guess = fontfit.estimate(text, ink, "Arial", bold)
    assert guess is not None
    assert abs(guess[0] - size) < 0.4
    assert abs(guess[1] - 100 / PX) < 0.3          # the baseline
    assert fontfit.is_bold(text, "Arial", fontfit.stroke(mask), size * PX) == bold
    fit = fontfit.fit(text, ink, "Arial", bold)
    assert fit.size == size and fit.scale == 100
    assert abs(fit.x - 40 / PX) < 0.3              # the first letter's origin, not its ink
    assert abs(fit.baseline - 100 / PX) < 0.3
    assert abs(fit.spacing) < 0.05 * size


def test_a_line_wider_or_narrower_than_the_font_gets_spacing_then_stretching() -> None:
    text = "Account Number"
    _, ink = _print(text, "Arial", False, 9.0)
    wide = (ink[0], ink[1], ink[0] + 1.08 * (ink[2] - ink[0]), ink[3])
    fit = fontfit.fit(text, wide, "Arial", False)
    assert fit.scale == 100 and fit.spacing > 0
    assert abs(fit.x + fit.width - wide[2]) < 0.01
    narrow = (ink[0], ink[1], ink[0] + 0.6 * (ink[2] - ink[0]), ink[3])
    fit = fontfit.fit(text, narrow, "Arial", False)
    assert fit.scale < 100 and abs(fit.spacing) <= fontfit.SPACING_MAX * fit.size


def test_given_size_and_baseline_are_kept() -> None:
    _, ink = _print("Due Date", "Arial", True, 9.0)
    fit = fontfit.fit("Due Date", ink, "Arial", True, size=9.2, baseline=30.0)
    assert fit.size == 9.0 and fit.baseline == 30.0  # half points


def test_signs_are_sized_by_their_width() -> None:
    _, ink = _print("--", "Arial", True, 9.0)
    assert abs(fontfit.size_across("--", ink, "Arial", True) - 9.0) < 0.5


def test_turned_text_is_far_taller_for_its_width_than_text_printed_across() -> None:
    assert fontfit.aspect("If") > 1.0 > 0.2 > fontfit.aspect("746000001")


def test_drawn_words_are_kept_small() -> None:
    """Thousands are kept while records are checked: bytes, and only the letters' own."""
    drawn = fontfit._drawn("Account", "Arial", False)
    assert drawn.dtype == np.uint8 and drawn.base is None
    assert drawn.min() == 0 and drawn.max() == 255
    assert fontfit._drawn.cache_info().maxsize <= 2048
