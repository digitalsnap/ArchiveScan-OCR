"""The tools that make the ID training lines (tools/id_training): what they write, without
training anything."""

from __future__ import annotations

import random

import numpy as np
import pytest

from app.engine.idcard import MRZ_CHARS, check_digit
from tools.id_training import make_lines


def test_the_lines_are_id_text_and_mrz_rows_carry_their_check_digits() -> None:
    rng = random.Random(7)
    lines = [make_lines.text_for(rng) for _ in range(400)]
    rows = [text for text, mrz in lines if mrz]
    assert rows and len(rows) < len(lines)
    for row in rows:
        assert len(row) == 44 and set(row) <= set(MRZ_CHARS)
        if not row.startswith("P<"):  # the data row: number, birth and expiry are checked
            assert row[9] == check_digit(row[:9]) and row[19] == check_digit(row[13:19])
            assert row[27] == check_digit(row[21:27])
            assert row[43] == check_digit(row[0:10] + row[13:20] + row[21:43])
    assert all(text == " ".join(text.split()) for text, _ in lines)  # single spaces only


def test_a_box_file_covers_the_whole_line() -> None:
    assert make_lines.line_box("12 MAR 1985", 210, 30).splitlines() == [
        "WordStr 0 0 210 30 0 #12 MAR 1985", "\t 210 0 211 30 0"]


def test_a_rendered_line_is_cleaned_like_a_page_and_checked_for_legibility() -> None:
    if not (make_lines.FONTS / "arial.ttf").is_file():
        pytest.skip("needs the Windows fonts")
    rgb, mask = make_lines.render(random.Random(3), "DATE OF BIRTH 12 MAR 1985", False)
    assert rgb.ndim == 3 and rgb.shape[:2] == mask.shape and mask.any()
    image = make_lines.cleaned(rgb)
    assert image.shape == mask.shape and image.dtype == np.uint8
    assert make_lines.legible(image, mask)
    assert not make_lines.legible(np.full_like(image, 255), mask)  # the text washed out
