"""Small print is read again from an enlarged copy, with English trained on small print when
it is installed; ordinary print is read once, as it is, with plain English."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.engine import imageio
from app.engine.imageio import PageImage
from app.engine.ocr.base import OcrWord
from app.engine.pipeline import (
    PRINT_MODEL,
    PipelineOptions,
    large_print_checked,
    process_page,
)
from tests.bill_page import render_bill
from tests.fakes import FakeEngine


class PrintModelEngine(FakeEngine):
    """Reads one word at the same place on whatever image it is given, and notes how."""

    def __init__(self, installed: bool) -> None:
        super().__init__()
        self.installed = installed
        self.read: list[tuple[str, tuple[int, int]]] = []

    def available_languages(self) -> list[str]:
        return ["ceb", "eng", "fil", *([PRINT_MODEL] if self.installed else [])]

    def recognize(self, image: np.ndarray, languages: str, dpi: int | None = None
                  ) -> list[OcrWord]:
        height, width = image.shape[:2]
        self.read.append((languages, (height, width)))
        return [OcrWord("Statement", round(0.55 * width), round(0.75 * height),
                        round(0.1 * width), round(0.01 * height), 95.0, 1, 1, 1, 1)]


@pytest.mark.parametrize("installed", [True, False])
def test_small_print_is_read_enlarged_with_the_model_for_it(installed: bool) -> None:
    engine = PrintModelEngine(installed)
    bill = render_bill(300)  # 6- to 9-point print
    result = process_page(PageImage(bill, 300, 0), engine, PipelineOptions())
    step = next(s for s in result.steps if s.startswith("read-enlarged:"))
    scale = float(step.split(":")[1])
    assert scale >= 1.5
    page_height, page_width = result.display_image.shape[:2]
    # read as it is first (an ID or not; which large print is text), then for its text
    assert engine.read[0] == ("eng+fil", (page_height, page_width))
    languages, (height, width) = engine.read[1]  # (then the boxed digits, on their own)
    assert (height, width) == (round(page_height * scale), round(page_width * scale))
    assert languages == (f"{PRINT_MODEL}+fil" if installed else "eng+fil")
    assert (f"model:{PRINT_MODEL}" in result.steps) == installed
    word = next(w for w in result.ocr.words if w.text == "Statement")
    assert abs(word.left - 0.55 * page_width) <= 2  # on the page, not on the larger copy
    assert abs(word.top - 0.75 * page_height) <= 2
    assert abs(word.width - 0.1 * page_width) <= 2


def test_ordinary_print_is_read_as_it_is_with_plain_english(samples_dir: Path) -> None:
    engine = PrintModelEngine(installed=True)
    page = imageio.load_pages(samples_dir / "table_eng_01.png")[0]  # 12-point print
    result = process_page(page, engine, PipelineOptions())
    assert not [s for s in result.steps if s.startswith(("read-enlarged:", "model:"))]
    assert engine.read == [("eng+fil", result.display_image.shape[:2])]  # once


def _word(text: str, left: int, top: int, height: int, conf: float = 90.0) -> OcrWord:
    return OcrWord(text, left, top, 20 * len(text), height, conf, 1, 1, 1, 1)


def test_large_print_is_kept_only_where_the_plain_reading_found_text() -> None:
    """Read again for small print, the big letters of a poster are read as text; the page
    read as it is found no sure text there, so they stay in the picture. A heading read
    surely both times stays."""
    small = [_word(f"w{n}", 40 * n, 500, 20) for n in range(10)]  # the small print
    heading = _word("STATEMENT", 100, 50, 60)
    poster = _word("DIE", 300, 300, 70)
    plain = [*small, _word("STATEMENT", 102, 52, 58), _word("np", 300, 300, 70, conf=30.0)]
    kept = large_print_checked([*small, heading, poster], plain)
    assert heading in kept and poster not in kept
    assert all(word in kept for word in small)
    assert large_print_checked([], plain) == []
