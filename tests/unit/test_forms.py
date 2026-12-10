"""Forms: dotted fill-in lines, white headings on dark bars, and rows in reading order."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.engine.document import document_from_layout
from app.engine.forms import (
    FORM_LINES,
    dark_bars,
    drop_form_junk,
    erase_fill_lines,
    flip_dark_bars,
    form_rows,
    join_bar_pieces,
    off_bars,
)
from app.engine.geometry import page_setup
from app.engine.imageio import PageImage
from app.engine.ocr.base import OcrWord
from app.engine.pipeline import PipelineOptions, build_document, process_page
from app.engine.preprocess import to_gray
from tests.bill_page import render_bill
from tests.form_photo import ROWS, font, photograph, render_form, tilted_corners


def _ink(image: np.ndarray, box: tuple[int, int, int, int]) -> int:
    x0, y0, x1, y1 = box
    return int((image[y0:y1, x0:x1] < 128).sum())


def test_dotted_fill_in_lines_are_erased_and_labels_kept() -> None:
    form = render_form(dpi=200)
    out, found = erase_fill_lines(form.image, form.dpi)
    assert len(found) == len(ROWS) * 2
    for box in form.leaders:
        assert _ink(form.image, box) > 0
        assert _ink(out, box) == 0
        # each line's box is reported: where it starts and ends, for the dotted tab later
        x0, y0, x1, y1 = box
        assert any(abs(x - x0) <= 8 and abs(x + w - x1) <= 8 and y0 <= y + h / 2 <= y1
                   for x, y, w, h in found)
    for box in form.labels:  # every letter, period and the dot of each i stays
        assert _ink(out, box) == _ink(form.image, box)


def test_periods_ellipses_and_hyphens_in_text_are_not_fill_in_lines() -> None:
    page = Image.new("L", (1700, 500), 255)
    draw = ImageDraw.Draw(page)
    text_font = font(28)
    draw.text((50, 50), "Brgy. Poblacion, Mun. of San Jose... e.g. i.e. 1-2-3 - - -",
              fill=0, font=text_font)
    draw.text((50, 150), "Initial: i i i i i   Ref. No. 2024-001", fill=0, font=text_font)
    image = np.asarray(page).copy()
    out, found = erase_fill_lines(image, 200)
    assert found == []
    assert np.array_equal(out, image)


def test_thin_underlines_are_erased() -> None:
    page = Image.new("L", (1700, 300), 255)
    draw = ImageDraw.Draw(page)
    draw.text((50, 100), "SIGNATURE", fill=0, font=font(28))
    draw.line((300, 128, 1200, 128), fill=0, width=2)
    image = np.asarray(page).copy()
    out, found = erase_fill_lines(image, 200)
    assert len(found) == 1 and abs(found[0][0] - 300) <= 2 and abs(found[0][2] - 900) <= 3
    assert _ink(out, (300, 120, 1200, 136)) == 0
    assert _ink(out, (50, 90, 290, 140)) == _ink(image, (50, 90, 290, 140))


def _dots(image: np.ndarray, x: int, y: int, spaces: list[int]) -> int:
    """Draw 3x3 dots along row ``y`` with the given white spaces between them; returns the end."""
    for space in [0, *spaces]:
        x += space
        image[y:y + 3, x:x + 3] = 0
        x += 3
    return x


def test_only_evenly_spaced_dots_make_a_fill_in_line() -> None:
    # A printed dotted line repeats one gap; the security pattern of an ID or the grain of a
    # photo leaves specks in a row too, but their gaps vary (``EVEN_DOTS``).
    image = np.full((300, 900), 255, np.uint8)
    end = _dots(image, 100, 80, [5] * 30)
    _dots(image, 100, 200, [2, 8, 4, 9, 1, 7, 3, 9, 2, 8, 1, 9, 4, 7, 2, 9, 3, 8, 1, 9] * 2)
    out, found = erase_fill_lines(image, 200)
    assert len(found) == 1
    x, y, w, h = found[0]
    assert abs(x - 100) <= 2 and abs(x + w - end) <= 2 and y <= 81 <= y + h
    assert _ink(out, (90, 70, end + 10, 95)) == 0
    assert _ink(out, (90, 190, 800, 215)) == _ink(image, (90, 190, 800, 215))


def test_grey_page_lines_are_erased_too() -> None:
    form = render_form(dpi=200)
    grey = (form.image.astype(np.float32) * 0.6 + 80).astype(np.uint8)  # not black and white
    out, found = erase_fill_lines(grey, form.dpi)
    assert len(found) == len(ROWS) * 2
    assert all(out[y0:y1, x0:x1].min() > 200 for x0, y0, x1, y1 in form.leaders)


def test_white_heading_on_dark_bar_becomes_black_on_white() -> None:
    form = render_form(dpi=200)
    out, bars, on_bars, _ = flip_dark_bars(form.image, form.image, form.dpi)
    assert len(bars) == 1 and len(on_bars) == 1
    x0, y0, x1, y1 = form.bar
    bx, by, bw, bh = bars[0]
    assert max(abs(bx - x0), abs(by - y0), abs(bx + bw - x1), abs(by + bh - y1)) <= 3
    # the words on it: inside the bar, around the white letters drawn
    ys, xs = np.nonzero(form.letters)
    tx, ty, tw, th = on_bars[0]
    assert bx <= tx and tx + tw <= bx + bw and by <= ty and ty + th <= by + bh
    assert max(abs(tx - xs.min()), abs(ty - ys.min()), abs(tx + tw - 1 - xs.max()),
               abs(ty + th - 1 - ys.max())) <= 6
    letters = form.letters[y0:y1, x0:x1]
    region = out[y0:y1, x0:x1]
    assert (region[letters] < 128).mean() > 0.8    # the letters are now ink
    assert (region[~letters] > 128).mean() > 0.9   # the bar around them is paper
    assert np.array_equal(out[y1 + 20:], form.image[y1 + 20:])  # nothing else changed


def test_a_bar_running_off_the_photo_keeps_the_letters_at_its_edge() -> None:
    # the photo cuts the bar at its left end, 2 px before the first letter: too thin a strip
    # of bar to be seen as part of it, unless the bar is closed along the edge
    heading = font(48, bold=True)
    probe = Image.new("L", (200, 100), 0)
    ImageDraw.Draw(probe).text((0, 0), "E", fill=255, font=heading)
    left = 2 - int(np.nonzero(np.asarray(probe))[1].min())
    page = Image.new("L", (1700, 400), 255)
    letters = Image.new("L", (1700, 400), 0)
    ImageDraw.Draw(page).rectangle((0, 100, 1000, 172), fill=40)
    for image in (page, letters):
        ImageDraw.Draw(image).text((left, 112), "EMPLOYMENT HISTORY", fill=255, font=heading)
    image = np.asarray(page).copy()
    drawn = np.asarray(letters) > 128
    out, bars, on_bars, _ = flip_dark_bars(image, image, 200)
    assert len(bars) == 1 and bars[0][0] == 0
    assert abs(on_bars[0][0] - np.nonzero(drawn)[1].min()) <= 2  # the words start at the "E"
    first = drawn.copy()
    first[:, 30:] = False
    assert (out[first] < 128).mean() > 0.8             # the "E" turned to ink like the rest
    assert (out[drawn] < 128).mean() > 0.8


def test_a_tall_banner_with_a_one_line_title_is_turned_and_its_dots_stay() -> None:
    gray = to_gray(render_bill(300))  # a bill's banner: about 6% of it is white letters
    out, bars, _, _ = flip_dark_bars(gray, gray, 300)
    assert bars == [(0, 0, 2550, 333)]
    line = (out[160:205, 1575:1880] < 128).astype(np.uint8)  # "www.example.invalid", 7 pt
    _, _, stats, _ = cv2.connectedComponentsWithStats(line)
    areas = stats[1:, cv2.CC_STAT_AREA]
    assert (areas < 0.3 * np.median(areas)).sum() == 4  # two full stops, the dots of two i


def test_bold_titles_and_black_boxes_are_not_bars() -> None:
    page = Image.new("L", (1700, 700), 255)
    draw = ImageDraw.Draw(page)
    draw.text((100, 60), "CERTIFICATION", fill=0, font=font(120, bold=True))
    draw.rectangle((100, 400, 900, 470), fill=0)  # a redaction: no letters inside
    assert dark_bars(np.asarray(page), 200) == []


def _word(text: str, left: int, top: int, block: int, line: int, conf: float = 95.0,
          height: int = 30) -> OcrWord:
    return OcrWord(text, left, top, 20 * len(text), height, conf, block=block, par=1, line=line)


def test_leftovers_of_dots_and_frames_are_dropped_but_answers_kept() -> None:
    line = (300, 128, 600, 4)  # a dotted fill-in line under y 128..132
    words = [_word("NAME", 100, 100, 1, 1),
             _word("oo,", 400, 105, 1, 1, conf=20),          # dots read as letters
             _word("JUAN", 320, 100, 1, 1, conf=91),         # a typed answer on the line
             _word("@", 700, 100, 1, 1, conf=30),            # no letter or digit
             _word("NG", 900, 40, 1, 1, conf=41, height=110),  # the corner of a photo box
             _word("Brgy", 700, 300, 1, 2, conf=45)]         # unsure, but a real word
    kept = [w.text for w in drop_form_junk(words, [line])]
    assert kept == ["NAME", "JUAN", "Brgy"]


def test_marks_beside_words_stay_and_frame_edges_go() -> None:
    line = (160, 330, 600, 4)
    words = [_word("TEL.", 100, 100, 1, 1),
             OcrWord("-", 190, 100, 10, 30, 70.0),             # TEL. - 123: means something
             _word("SEX", 220, 100, 1, 1),
             OcrWord(")", 285, 100, 10, 30, 80.0),             # a bracket alone: a speck
             OcrWord("-", 1500, 400, 10, 30, 90.0),            # a dash with nothing near
             _word("wn", 900, 20, 1, 1, conf=84, height=100),  # a frame edge read with care
             _word("BIO-DATA", 1100, 20, 1, 1, conf=90, height=100),  # a big title stays
             _word("NAME__", 100, 200, 1, 2),                  # the end of a line read as _
             _word("(BEGIN", 400, 200, 1, 2, conf=0),          # faint, but text-sized
             _word("xqzv", 700, 200, 1, 2, conf=5, height=50),  # nothing read, too tall
             _word("MU.", 100, 310, 1, 3, conf=40),            # unsure label left of its line
             _word("I", 300, 290, 1, 3, conf=50, height=45),   # one tall letter: a shadow
             OcrWord("|", 90, 500, 10, 32, 59.0),              # "I hereby certify"
             _word("hereby", 108, 500, 1, 4),
             OcrWord("|", 600, 500, 10, 32, 59.0),             # a box's edge beside a label
             _word("PHOTO", 618, 500, 1, 4)]
    kept = [w.text for w in drop_form_junk(words, [line])]
    assert kept == ["TEL.", "-", "SEX", "BIO-DATA", "NAME", "(BEGIN", "MU.", "I", "hereby",
                    "PHOTO"]


def test_pieces_of_a_bar_heading_are_joined_again() -> None:
    def piece(text: str, left: int, width: int, conf: float = 90.0) -> OcrWord:
        return OcrWord(text, left, 100, width, 40, conf)

    words = [piece("EM", 100, 40), piece("PLOYM", 145, 100), piece("E", 250, 20, conf=60),
             piece("NT", 275, 40), piece("H", 330, 20), piece("|", 355, 5),
             piece("STORY", 365, 100), piece(".", 470, 5), piece("(BEGIN", 600, 120)]
    bar = (90, 90, 400, 60)  # "(BEGIN" is beside the bar, not on it
    joined = join_bar_pieces(words, [bar])
    assert [w.text for w in joined] == ["EMPLOYMENT", "HISTORY", ".", "(BEGIN"]
    employment = joined[0]
    assert (employment.left, employment.right, employment.conf) == (100, 315, 60.0)
    assert join_bar_pieces(words, []) == words


def test_fill_in_lines_inside_a_bar_are_its_edge() -> None:
    lines = [(100, 50, 300, 4), (100, 500, 300, 4)]
    assert off_bars(lines, [(90, 30, 400, 60)]) == [(100, 500, 300, 4)]


def test_form_rows_puts_each_row_together_in_reading_order() -> None:
    # Tesseract's order: the left column of labels, then the right column
    words = [_word("NAME", 100, 100, 1, 1), _word("ADDRESS", 100, 200, 1, 2),
             _word("AGE", 900, 104, 2, 1), _word("SEX", 900, 196, 2, 2)]
    rows = form_rows(words)
    assert [w.text for w in rows] == ["NAME", "ADDRESS", "AGE", "SEX"]  # indices unchanged
    key = {w.text: (w.block, w.par, w.line) for w in rows}
    assert key["NAME"] == key["AGE"] and key["ADDRESS"] == key["SEX"]
    assert key["NAME"][1] < key["ADDRESS"][1]
    assert [w.word for w in rows] == [1, 1, 2, 2]
    assert form_rows([]) == []


@pytest.mark.ocr
def test_photo_of_a_form_reads_row_by_row_on_the_right_paper(engine) -> None:
    form = render_form(dpi=220)
    size = (2100, 2800)
    photo = photograph(form.image, tilted_corners(*size), size)
    result = process_page(PageImage(photo.image, None, 0), engine,
                          PipelineOptions(languages="eng"))
    assert "paper:flatten" in result.steps
    assert any(step.startswith("fill-lines:") for step in result.steps)
    assert int(next(s for s in result.steps if s.startswith("fill-lines:")).split(":")[1]) \
        >= FORM_LINES
    setup = page_setup(result.layout)
    assert setup is not None and (setup.width, setup.height) == (8.5, 11.0)

    text = build_document([result], 70).plain_text()
    lines = [line for line in text.splitlines() if line.strip()]
    assert "PERSONAL DATA" in text
    for left, right in ROWS[:6]:  # each row's two labels on one line, left first
        assert any(left in line and right in line and line.index(left) < line.index(right)
                   for line in lines), (left, right, lines)

    # the Word document mirrors the form: tab stops where the labels sit, dotted where the
    # paper has a fill-in line, and the heading white on its dark bar
    doc = document_from_layout([result.layout], 70)
    row = next(b for b in doc.blocks if b.text.startswith("GIVEN NAME"))
    assert row.text == "GIVEN NAME\tSURNAME\t"
    assert [dotted for _, dotted in row.tabs] == [True, True]
    second, end = (position for position, _ in row.tabs)
    assert 0.45 < second / end < 0.6  # SURNAME starts near the middle of the page, as drawn
    rows = [b for b in doc.blocks if "\t" in b.text]
    assert len(rows) >= len(ROWS)
    assert all(b.tabs[0][0] == pytest.approx(second, abs=6) for b in rows[:6])  # a column
    heading = next(b for b in doc.blocks if "PERSONAL" in b.text)
    assert all(r.bar for r in heading.runs if r.text.strip())
    assert all(b.font_size and 7 <= b.font_size <= 14 for b in rows)
    junk = [w.text for w in result.ocr.words
            if len(w.text) >= 5 and len(set(w.text.lower()) - set(".,:;'")) <= 3]
    assert not junk, junk  # dots read as letters ("aaaasaaa", "sesese")
