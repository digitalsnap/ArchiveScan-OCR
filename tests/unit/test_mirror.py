"""The mirror copy of a page: the page picture with the words lifted off and fitted as text."""

from __future__ import annotations

from dataclasses import replace

import cv2
import numpy as np
import pytest

from app.engine import fontfit
from app.engine.imageio import PageImage
from app.engine.mirror import MirrorPage, build_page
from app.engine.mirror_text import PageText, Placed
from app.engine.ocr.base import OcrWord
from app.engine.pdftext import read_page, render_without_text
from app.engine.pipeline import PipelineOptions, process_page
from tests.bill_page import (
    DARK,
    PAGE,
    Picture,
    Rect,
    Text,
    bill_parts,
    render_bill,
    texts,
    write_bill_pdf,
)
from tests.form_photo import font

DPI = 300
PX = DPI / 72

pytestmark = pytest.mark.skipif("Arial" not in fontfit.installed(),
                                reason="the standard Windows fonts are not installed")


def _words(lines: list[Text], drawn_at: int = DPI) -> list[OcrWord]:
    """Each line's words where the bill drew them, as the engine would report them.
    ``drawn_at``: the bill was drawn at this DPI and enlarged to DPI (see ``_blurred``);
    small letters are drawn a little wider or narrower than at DPI, so the words are where
    they ended up."""
    px, up = drawn_at / 72, DPI / drawn_at
    words = []
    for block, line in enumerate(lines, start=1):
        face = font(max(1, round(line.size * px)), bold=line.bold)
        x, baseline = line.x * px, line.baseline * px
        offset = 0.0
        for number, text in enumerate(line.text.split(" "), start=1):
            left, top, right, bottom = face.getbbox(text, anchor="ls")
            x0, y0 = round((x + offset + left) * up), round((baseline + top) * up)
            words.append(OcrWord(text, x0, y0, round((x + offset + right) * up) - x0,
                                 round((baseline + bottom) * up) - y0, 95.0, block, 1, 1,
                                 number))
            offset += face.getlength(text + " ")
    return words


def _as_read(words: list[OcrWord]) -> PageText:
    return PageText({i: Placed(w.text) for i, w in enumerate(words)})


def _plain(parts) -> np.ndarray:
    """The bill drawn without its upright text: what erasing should leave."""
    return render_bill(DPI, [p for p in parts if not isinstance(p, Text) or p.turned])


def _region(box: tuple[float, float, float, float]) -> tuple[slice, slice]:
    x0, y0, x1, y1 = (round(v * PX) for v in box)
    return slice(y0, y1), slice(x0, x1)


@pytest.fixture(scope="module")
def bill() -> tuple[np.ndarray, list[OcrWord], MirrorPage]:
    image = render_bill(DPI)
    words = _words(texts())
    return image, words, build_page(image, DPI, words, _as_read(words))


def _line(page: MirrorPage, text: str, near: Text | None = None):
    found = [line for line in page.lines if line.text == text]
    assert found, text
    if near is None:
        return found[0]
    return min(found, key=lambda line: abs(line.fit.baseline - near.baseline)
               + abs(line.fit.x - near.x))


def test_the_letters_are_erased_and_nothing_else_changes(bill) -> None:
    image, _, page = bill
    parts = bill_parts()
    plain = _plain(parts).astype(int)
    background = page.background.astype(int)
    assert background.shape == image.shape
    off = np.abs(background - plain).max(axis=2)
    assert (off > 60).mean() < 0.001          # the text is gone, white paper or banner alike
    assert np.median(off[image.min(axis=2) < 128]) <= 8   # ... even where the letters were
    for part in parts:
        if isinstance(part, Picture | Rect) and not (isinstance(part, Picture)
                                                     and part.y0 == 0):
            rows, cols = _region((part.x0, part.y0, part.x1, part.y1))
            changed = off[rows, cols] > 60
            assert changed.mean() < 0.002, part  # pictures, boxes, rules and shading stay


def test_boxed_digits_are_drawn_one_in_each_box_and_the_walls_stay(bill) -> None:
    image, _, page = bill
    digits = [p for p in texts() if p.baseline > 530 and len(p.text) == 1]
    for digit in digits:
        line = _line(page, digit.text, digit)
        assert abs(line.fit.x - digit.x) < 1.0 and abs(line.fit.baseline - digit.baseline) < 1.0
        assert abs(line.fit.size - digit.size) <= 0.5
    walls = [p for p in bill_parts() if isinstance(p, Rect) and p.y0 == 533]
    for wall in walls:
        rows, cols = _region((wall.x0, wall.y0, wall.x0 + 0.8, wall.y1))  # its left wall
        assert np.array_equal(page.background[rows, cols], image[rows, cols])


def test_each_line_gets_its_size_place_weight_and_colour(bill) -> None:
    _, _, page = bill
    for line in texts():
        if line.baseline > 530 and len(line.text) == 1:
            continue  # boxed digits: see above
        drawn = _line(page, line.text, line)
        assert drawn.fit.family == "Arial"
        assert abs(drawn.fit.size - line.size) <= 0.5, line
        assert drawn.fit.bold == line.bold, line
        assert abs(drawn.fit.baseline - line.baseline) < 0.6, line
        assert abs(drawn.fit.x - line.x) < 0.6, line
        colour = np.array([int(drawn.color[i:i + 2], 16) for i in (0, 2, 4)])
        assert np.abs(colour - np.array(line.color)).max() <= 40, line


def test_readings_not_to_be_trusted_stay_in_the_picture() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    turned = next(p for p in bill_parts() if isinstance(p, Text) and p.turned)
    junk = [
        OcrWord("746000001", round(turned.x * PX) - 25, round((turned.baseline - 36) * PX),
                22, 152, 96.0, 90, 1, 1, 1),            # turned text, read sure enough
        OcrWord("GOLVECY", round(55 * PX), round(335 * PX), 470, 90, 52.0, 91, 1, 1, 1),
        OcrWord("9", round(230 * PX), round(500 * PX), 5, 12, 65.0, 92, 1, 1, 1),
        OcrWord("@", round(180 * PX), round(390 * PX), 105, 125, 84.0, 93, 1, 1, 1),
    ]
    page = build_page(image, DPI, words + junk, _as_read(words + junk))
    drawn = {line.text for line in page.lines}
    assert not drawn & {"746000001", "GOLVECY", "9", "@"}
    for word in junk:
        rows = slice(word.top, word.bottom)
        cols = slice(word.left, word.right)
        assert np.array_equal(page.background[rows, cols], image[rows, cols])


def test_a_corrected_reading_is_lifted() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    index = next(i for i, w in enumerate(words) if w.text == "Monthly"
                 and words[i + 1].text == "Plan")
    words[index] = replace(words[index], text="Mcnthly", conf=30.0)
    text = _as_read(words)
    assert "Monthly Plan" not in {line.text for line in build_page(image, DPI, words,
                                                                    text).lines}
    text.words[index] = Placed("Monthly")
    assert "Monthly Plan" in {line.text for line in build_page(image, DPI, words, text).lines}


def test_a_deleted_word_is_left_in_the_picture() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    index = next(i for i, w in enumerate(words) if w.text == "Bill")
    text = _as_read(words)
    del text.words[index]
    page = build_page(image, DPI, words, text)
    word = words[index]
    rows, cols = slice(word.top, word.bottom), slice(word.left, word.right)
    assert np.array_equal(page.background[rows, cols], image[rows, cols])
    assert "no. 7" in {line.text for line in page.lines}


def test_review_marks_and_typed_text_are_carried(bill) -> None:
    image, words, _ = bill
    text = _as_read(words)
    total = next(i for i, w in enumerate(words) if w.text == "Total")
    text.words[total] = Placed("Total", weak=True, ai_from="Tota1")
    text.typed.append((total, "Checked by the records office"))
    page = build_page(image, DPI, words, text)
    line = next(line for line in page.lines if line.text == "Total")
    assert line.runs[0].weak and line.runs[0].ai_from == "Tota1"
    typed = next(line for line in page.lines if line.text == "Checked by the records office")
    assert typed.fit.baseline > line.fit.baseline and typed.fit.x == line.fit.x
    assert typed.fit.size == line.fit.size


def test_lines_the_engine_split_on_one_row_are_one_line() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    last = next(i for i, w in enumerate(words) if w.text == "immediately.")
    for i in range(last + 1, last + 3):  # "If no" read as a block of its own
        words[i] = replace(words[i], block=99)
    page = build_page(image, DPI, words, _as_read(words))
    assert "Please examine your Statement of Account immediately. If no" in {
        line.text for line in page.lines}


def test_the_paper_is_the_page_setup_when_the_picture_fits_it(bill) -> None:
    _, _, page = bill
    assert (page.width, page.height) == pytest.approx(PAGE, abs=0.5)
    assert (page.image_width, page.image_height) == pytest.approx(PAGE, abs=0.5)


def test_a_pdf_page_keeps_the_files_text_and_style(tmp_path) -> None:
    path = write_bill_pdf(tmp_path / "bill.pdf")
    image, words = read_page(path, 0, DPI)
    assert words is not None
    background = render_without_text(path, 0, DPI)
    page = build_page(image, DPI, words, None, background=background, from_file=True)
    assert page.background is not None and np.array_equal(page.background, background)
    boxed = [line for line in texts() if line.baseline > 530 and len(line.text) == 1]
    row = _line(page, " ".join(line.text for line in boxed))  # evenly spaced, like the boxes
    assert abs(row.fit.x - boxed[0].x) < 0.6 and abs(row.fit.width - (
        boxed[-1].x + 4.8 - boxed[0].x)) < 1.0
    for line in texts():
        if line in boxed:
            continue
        drawn = _line(page, line.text, line)
        assert drawn.fit.family == "Arial"  # Helvetica in the file
        assert drawn.fit.size == line.size
        assert drawn.fit.bold == line.bold
        assert abs(drawn.fit.baseline - line.baseline) < 0.3
        assert abs(drawn.fit.x - line.x) < 0.6
        assert drawn.color == "{:02X}{:02X}{:02X}".format(*line.color)


def _blurred(parts=None) -> np.ndarray:
    """The bill as a 96 dpi screenshot enlarged to 300 dpi: soft, blurred print."""
    small = render_bill(96, parts)
    sharp = render_bill(DPI, parts)
    return cv2.resize(small, (sharp.shape[1], sharp.shape[0]), interpolation=cv2.INTER_CUBIC)


def _row(words: list[OcrWord], text: str) -> list[int]:
    first = next(i for i, w in enumerate(words) if " ".join(
        w.text for w in words[i:i + len(text.split(" "))]) == text)
    return list(range(first, first + len(text.split(" "))))


NOTICE = ("This notice is made up for testing. We may send basic account",
          "information to a credit bureau as the law allows. Learn more")


def test_a_line_the_engine_ran_over_two_printed_rows_is_drawn_as_two() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    upper, lower = _row(words, NOTICE[0]), _row(words, NOTICE[1])
    key = words[upper[0]]
    for number, i in enumerate(upper):  # numbered across the two rows, as Tesseract may
        words[i] = replace(words[i], word=2 * number + 1)
    for number, i in enumerate(lower):
        words[i] = replace(words[i], block=key.block, par=key.par, line=key.line,
                           word=2 * number + 2)
    page = build_page(image, DPI, words, _as_read(words))
    drawn = {line.text: line for line in page.lines}
    for text in NOTICE:
        printed = next(p for p in texts() if p.text == text)
        assert abs(drawn[text].fit.baseline - printed.baseline) < 0.6
        assert abs(drawn[text].fit.size - printed.size) <= 0.5


def test_a_word_read_again_stays_on_its_line() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    fiber = next(i for i, w in enumerate(words) if w.text == "Fiber")
    words.append(words.pop(fiber))  # read again: kept at the end, with its line's numbers
    page = build_page(image, DPI, words, _as_read(words))
    assert "Plan 999 Fiber 50Mbps - Data Only" in {line.text for line in page.lines}


def test_a_word_box_taking_in_the_row_below_does_not_change_the_line() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    upper, lower = _row(words, NOTICE[0]), _row(words, NOTICE[1])
    reach = words[lower[0]].top + 7  # into the tops of the row below, as on a screenshot
    for i in upper:
        if words[i].text in ("testing.", "basic"):  # read unsurely: left in the picture
            words[i] = replace(words[i], conf=30.0)
        if words[i].text in ("may", "send"):
            words[i] = replace(words[i], height=reach - words[i].top)
    page = build_page(image, DPI, words, _as_read(words))
    drawn = {line.text: line for line in page.lines}
    assert abs(drawn["We may send"].fit.size - 6.0) <= 0.5
    assert abs(drawn["We may send"].fit.baseline - 568.0) < 0.6
    assert abs(drawn[NOTICE[1]].fit.size - 6.0) <= 0.5


def test_a_lone_word_beside_print_left_in_the_picture_stays_there() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    turned = next(p for p in bill_parts() if isinstance(p, Text) and p.turned)
    left, bottom = round(turned.x * PX) - 25, round(turned.baseline * PX)
    junk = [OcrWord("46000001", left, bottom - 150, 22, 134, 96.0, 90, 1, 1, 1),  # turned
            OcrWord("7", left, bottom - 15, 22, 16, 95.0, 91, 1, 1, 1)]  # its first figure
    page = build_page(image, DPI, words + junk, _as_read(words + junk))
    assert "7" not in {line.text for line in page.lines}
    rows, cols = slice(bottom - 15, bottom + 1), slice(left, left + 22)
    assert np.array_equal(page.background[rows, cols], image[rows, cols])


def _icons(image: np.ndarray) -> list[OcrWord]:
    """A smiley and two stars drawn where the bill is blank, read as letters."""
    cv2.circle(image, (1380, 480), 40, DARK, 3)
    for eye in (1366, 1394):
        cv2.circle(image, (eye, 468), 7, DARK, -1)
    cv2.ellipse(image, (1380, 486), (22, 20), 0, 20, 160, DARK, 4)
    for middle in (1350, 1450):
        points = [(middle + round(r * np.sin(a)), 660 - round(r * np.cos(a)))
                  for k in range(10) for a, r in [(k * np.pi / 5, 40 if k % 2 == 0 else 16)]]
        cv2.fillPoly(image, [np.array(points, np.int32)], DARK)
    return [OcrWord("O", 1338, 438, 85, 85, 91.0, 90, 1, 1, 1),
            OcrWord("4%", 1310, 620, 180, 72, 90.0, 91, 1, 1, 1)]


def _unchanged(page: MirrorPage, image: np.ndarray, word: OcrWord) -> bool:
    inside = slice(word.top + 3, word.bottom - 3), slice(word.left + 3, word.right - 3)
    off = np.abs(page.background[inside].astype(int) - image[inside].astype(int)).max(axis=2)
    return bool((off > 60).mean() < 0.01)


def test_icons_read_as_letters_and_print_read_as_another_word_stay_in_the_picture() -> None:
    image = render_bill(DPI)
    junk = _icons(image)
    words = _words(texts())
    amount = next(i for i, w in enumerate(words) if w.text == "Amount")
    words[amount] = replace(words[amount], text="Ga")  # read wrongly, and surely
    page = build_page(image, DPI, words + junk, _as_read(words + junk))
    drawn = [line.text for line in page.lines]
    assert "O" not in drawn and not any("4%" in t or "Ga" in t.split() for t in drawn)
    assert all(_unchanged(page, image, word) for word in [*junk, words[amount]])
    assert "Plan 999 Fiber 50Mbps - Data Only" in drawn  # the bill's own print is lifted


def test_a_word_put_right_by_a_person_is_drawn_however_it_was_read() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    amount = next(i for i, w in enumerate(words) if w.text == "Amount")
    words[amount] = replace(words[amount], text="Ga")
    text = _as_read(words)
    text.words[amount] = Placed("Amount")
    page = build_page(image, DPI, words, text)
    assert any("Amount" in line.text.split() for line in page.lines)


def test_blurred_small_print_is_erased_whole_and_drawn_in_its_ink_colour() -> None:
    image = _blurred()
    words = _words(texts(), drawn_at=96)
    page = build_page(image, DPI, words, _as_read(words), soften=DPI / 96)
    parts = bill_parts()
    plain = _blurred([p for p in parts if not isinstance(p, Text) or p.turned]).astype(int)
    off = np.abs(page.background.astype(int) - plain).max(axis=2)
    inside = _region((41.5, 559.5, 260.5, 594.5))  # the small print's box, within its walls
    assert (off[inside] > 60).mean() < 0.015  # no letters run together left behind as rules
    walls = _region((40, 558, 262, 596))
    assert (off[walls] > 60).mean() < 0.015
    for line in texts():
        if line.size >= 9 and line.color == DARK and not line.turned:
            drawn = _line(page, line.text, line)
            colour = np.array([int(drawn.color[i:i + 2], 16) for i in (0, 2, 4)])
            assert np.abs(colour - np.array(DARK)).max() <= 25, line


@pytest.fixture(scope="module")
def read_bill(engine):
    """The made-up bill as an image read by Tesseract, and its mirror page."""
    result = process_page(PageImage(render_bill(DPI), DPI, 0), engine, PipelineOptions())
    words = result.ocr.words
    return result, build_page(result.display_image, result.dpi or DPI, words, _as_read(words))


@pytest.mark.ocr
def test_ruled_boxes_of_text_read_from_the_bill_are_drawn_as_text(read_bill) -> None:
    result, page = read_bill
    assert result.figures == []  # the boxes around "Amount to pay" and "Thank you" included
    drawn = " ".join(line.text for line in page.lines)
    for text in ("Amount to pay", "Php 1,250.00"):
        assert text in drawn
    for text, size in (("Amount to Pay", 10), ("(Total Amount Due)", 6),  # read as one line
                       ("Thank you for your payment.", 8)):
        assert _line(page, text).fit.size == pytest.approx(size, abs=0.5), text
    inside = page.background[_region((422, 744, 598, 766))].astype(int)
    assert (inside.min(axis=2) < 150).mean() < 0.002  # the letters erased off the shading
    assert np.abs(np.median(inside, axis=(0, 1)) - 230).max() <= 3  # the shading kept


@pytest.mark.ocr
def test_white_print_on_the_banner_is_read_exactly_and_drawn_white(read_bill) -> None:
    result, page = read_bill
    lines = {line.text for line in page.lines}
    for text in ("MADE-UP TELCO", "12 Sample Street, Sample City 1000", "help@example.invalid",
                 "www.example.invalid", "Hotline 000-0000"):
        assert text in lines, text
    title = _line(page, "MADE-UP TELCO")
    assert title.fit.size == pytest.approx(24, abs=1)
    assert min(int(title.color[i:i + 2], 16) for i in (0, 2, 4)) >= 230  # white, as printed
    assert "boxes:1" in result.steps  # the reference number's boxes, not the banner's 0s


def test_a_line_read_in_two_sizes_is_drawn_as_two() -> None:
    image = render_bill(DPI)
    words = _words(texts())
    big, small = _row(words, "Amount to Pay"), _row(words, "(Total Amount Due)")
    first = words[big[0]]
    for number, i in enumerate(big + small, start=1):  # as the engine read them: one line
        words[i] = replace(words[i], block=first.block, par=first.par, line=first.line,
                           word=number)
    page = build_page(image, DPI, words, _as_read(words))
    for text in ("Amount to Pay", "(Total Amount Due)"):
        printed = next(line for line in texts() if line.text == text)
        drawn = _line(page, text, printed)
        assert abs(drawn.fit.size - printed.size) <= 0.5, text
        assert abs(drawn.fit.x - printed.x) < 0.6, text
