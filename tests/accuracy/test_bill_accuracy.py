"""Small print: the words of the made-up bill read at scan and phone sizes.

A bill's notes and table labels are printed at 6 to 9 points. Read as they are, 84% of
its words come out right at 200 DPI and 56% at 150 DPI (0.9.0); the program reads small
print again from an enlarged copy (:func:`app.engine.preprocess.reading_scale`) and, when
it is installed, with English trained on small print (``eng_print``, tools/print_training).
The floors below are the share of the bill's words read exactly, a little under what the
program reaches (2026-12-10: 98.6, 96.2, 95.8, 91.5 without the model; 98.6, 97.2, 96.2,
92.0 with it), so a change that loses small print fails here.
"""

from __future__ import annotations

import io
from collections import Counter

import numpy as np
import pytest
from PIL import Image

from app.engine import imageio
from app.engine.pipeline import PRINT_MODEL, PipelineOptions, process_page
from tests.bill_page import render_bill, texts

pytestmark = [pytest.mark.ocr, pytest.mark.accuracy, pytest.mark.slow]

# (width in px of the Letter page, JPEG quality or None, recorded DPI): floors in percent
# of the words, without and with the small-print model
CASES = {
    "300 dpi scan": ((2550, None, 300), 97.0, 97.0),
    "200 dpi scan": ((1700, None, 200), 94.0, 95.0),
    "150 dpi scan": ((1275, None, 150), 93.0, 94.0),
    "phone copy, 1080 px": ((1080, 75, 96), 89.0, 90.0),
}


def _words(text: str) -> list[str]:
    return [w.strip(".,:;()").lower() for w in text.split() if w.strip(".,:;()")]


@pytest.fixture(scope="module")
def bill() -> Image.Image:
    return Image.fromarray(render_bill(300))


@pytest.mark.parametrize("case", list(CASES))
def test_the_small_print_of_a_bill_is_read(engine, bill: Image.Image, case: str) -> None:
    (width, quality, dpi), floor, trained_floor = CASES[case]
    image = bill.resize((width, round(bill.height * width / bill.width)), Image.LANCZOS)
    if quality:  # sent through a chat app
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, "JPEG", quality=quality)
        image = Image.open(io.BytesIO(buffer.getvalue()))
    page = imageio.PageImage(np.asarray(image.convert("RGB")), dpi, 0)
    result = process_page(page, engine, PipelineOptions(languages="eng+fil"))
    truth = Counter(w for t in texts() for w in _words(t.text))
    read = Counter(_words(" ".join(w.text for w in result.ocr.words)))
    share = 100 * sum((truth & read).values()) / sum(truth.values())
    trained = PRINT_MODEL in engine.available_languages()
    print(f"\n{case}: {share:.1f}% of the bill's words read exactly"
          f" ({'with' if trained else 'without'} {PRINT_MODEL})")
    assert share >= (trained_floor if trained else floor)
