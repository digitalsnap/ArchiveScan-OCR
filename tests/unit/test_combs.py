"""Rows of little boxes, one character in each (a TIN, a date, a ZIP code)."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.engine.combs import (
    MISCOUNT_CONF,
    SPACE,
    Comb,
    comb_words,
    erase_combs,
    find_combs,
    squeeze,
)
from app.engine.imageio import PageImage
from app.engine.ocr.base import OcrWord
from app.engine.pipeline import (
    PipelineOptions,
    build_document,
    process_page,
    put_boxed,
    read_combs,
)
from app.engine.preprocess import enlarge
from tests.box_form import BoxForm, render_box_form, shrunk
from tests.fakes import FakeEngine
from tests.form_photo import photograph, tilted_corners


def _inside(box: tuple[int, int, int, int], area: tuple[int, int, int, int]) -> bool:
    x, y, w, h = box
    x0, y0, x1, y1 = area
    return x0 - 3 <= x and x + w <= x1 + 3 and y0 - 3 <= y and y + h <= y1 + 3


def _found(form: BoxForm, combs: list[Comb]) -> list[int]:
    """Cells found in each row of boxes drawn."""
    return [sum(len(c.cells) for c in combs if _inside(c.box, row.box)) for row in form.rows]


@pytest.fixture(scope="module")
def form() -> BoxForm:
    return render_box_form(dpi=200)


def test_rows_of_boxes_are_found_cell_by_cell(form: BoxForm) -> None:
    combs = find_combs(form.image, form.dpi)
    # the dash between TIN groups, and the shaded cell holding it, are not cells
    assert _found(form, combs) == [row.cells for row in form.rows]
    tin = [c for c in combs if _inside(c.box, form.rows[1].box)]
    assert [len(c.cells) for c in tin] == [3, 3, 3, 5]
    assert all(any(_inside(c.box, row.box) for row in form.rows) for c in combs)


def test_a_page_shrunk_and_enlarged_again_still_has_its_boxes(form: BoxForm) -> None:
    """A chat app's copy at 90 DPI, enlarged to 300 before reading as the app does."""
    small = shrunk(form, 90)
    big, dpi, _ = enlarge(small, 90)
    combs = find_combs(big, dpi)
    scale = big.shape[1] / form.image.shape[1]
    rows = [(round(x0 * scale), round(y0 * scale), round(x1 * scale), round(y1 * scale))
            for x0, y0, x1, y1 in (row.box for row in form.rows)]
    assert [sum(len(c.cells) for c in combs if _inside(c.box, r)) for r in rows] \
        == [row.cells for row in form.rows]


def test_tick_boxes_tables_and_underlined_names_are_not_rows_of_boxes(form: BoxForm) -> None:
    combs = find_combs(form.image, form.dpi)
    # a tick box, a ruled table, a grid of numbers with boxes' shape, a name on an underline
    assert len(form.others) == 4
    for x0, y0, x1, y1 in form.others:
        assert not [c.box for c in combs
                    if c.box[0] < x1 and x0 < c.box[0] + c.box[2]
                    and c.box[1] < y1 and y0 < c.box[1] + c.box[3]]


def test_blank_and_text_pages_have_no_rows_of_boxes(samples_dir) -> None:
    assert find_combs(np.full((800, 600), 255, np.uint8), 200) == []
    page = np.asarray(Image.open(samples_dir / "clean_eng_01.png").convert("L"))
    assert find_combs(page, 300) == []
    table = np.asarray(Image.open(samples_dir / "table_eng_01.png").convert("L"))
    assert find_combs(table, 300) == []


def test_walls_and_edges_are_erased_and_characters_kept(form: BoxForm) -> None:
    combs = find_combs(form.image, form.dpi)
    out = erase_combs(form.image, combs, form.dpi)
    for comb in combs:
        x, y, w, h = comb.box
        region = out[y:y + h, x:x + w] < 128
        assert not region[:, :2].any() and not region[:, -2:].any()  # outer walls gone
        assert not region[:2].any() and not region[-2:].any()        # top and bottom edges
    year = combs[0]
    before = sum(int((form.image[cy + 3:cy + ch - 3, cx + 4:cx + cw - 4] < 128).sum())
                 for cx, cy, cw, ch in year.cells)
    after = sum(int((out[cy + 3:cy + ch - 3, cx + 4:cx + cw - 4] < 128).sum())
                for cx, cy, cw, ch in year.cells)
    assert after >= 0.95 * before  # the digits stay
    assert erase_combs(form.image, [], form.dpi) is form.image


def _cells(text: str, dpi: int = 200) -> tuple[np.ndarray, Comb]:
    """One row of square cells holding ``text`` (a space: an empty cell), drawn plainly."""
    cell, tall = round(0.17 * dpi), round(0.2 * dpi)
    page = Image.new("L", (cell * len(text) + 40, tall + 40), 255)
    draw = ImageDraw.Draw(page)
    from tests.form_photo import font

    face = font(round(0.15 * dpi))
    for i, ch in enumerate(text):
        if ch != " ":
            draw.text((20 + i * cell + cell / 2, 20 + tall / 2), ch, font=face, fill=0,
                      anchor="mm")
    cells = tuple((20 + i * cell, 20, cell, tall) for i in range(len(text)))
    return np.asarray(page).copy(), Comb(cells, (20, 20, cell * len(text), tall), ())


def test_squeezed_characters_sit_side_by_side_with_a_space_for_an_empty_cell() -> None:
    image, comb = _cells("12 4  ")
    out, places = squeeze(image, comb)
    assert [index for index, _, _ in places] == [0, 1, 3]
    height = comb.cells[0][3]
    (_, _, end_1), (_, start_3, _) = places[1], places[2]
    assert start_3 - end_1 >= SPACE * height  # the empty cell becomes a space
    assert places[1][1] - places[0][2] < 0.3 * height  # filled cells close up
    assert out.shape[1] < image.shape[1]
    assert squeeze(*_cells("   "))[1] == []


def test_each_run_of_filled_cells_is_one_word() -> None:
    image, comb = _cells("12 4")
    _, places = squeeze(image, comb)
    read = [OcrWord("12", places[0][1], 5, places[1][2] - places[0][1], 30, 93.0),
            OcrWord("4", places[2][1], 5, places[2][2] - places[2][1], 30, 95.0)]
    words = comb_words(comb, read, places)
    assert [(w.text, w.conf) for w in words] == [("12", 93.0), ("4", 95.0)]
    assert words[0].left == comb.cells[0][0] and words[0].right == comb.cells[1][0] + \
        comb.cells[1][2]
    assert words[1].left == comb.cells[3][0]
    # a reading with more characters than cells is not trusted
    split = [OcrWord("1", places[0][1], 5, 10, 30, 90.0), OcrWord("2l", places[1][1], 5, 10, 30,
                                                                  91.0)]
    assert [(w.text, w.conf) for w in comb_words(comb, split, places[:2])] \
        == [("12l", MISCOUNT_CONF)]


def test_what_was_read_in_the_boxes_gives_way_to_the_boxes_read_one_by_one() -> None:
    comb = Comb(((300, 100, 30, 40), (330, 100, 30, 40)), (298, 98, 64, 44), ())
    label = OcrWord("TIN", 100, 105, 60, 30, 95.0, 2, 1, 1, 1)
    junk = OcrWord("|2|6", 296, 100, 70, 40, 60.0, 7, 1, 1, 1)  # walls read as letters
    other = OcrWord("Amount", 900, 300, 100, 30, 96.0, 3, 1, 1, 1)
    boxed = [OcrWord("26", 300, 100, 60, 40, 96.0)]
    out = put_boxed([label, junk, other], boxed, [comb])
    assert [w.text for w in out] == ["TIN", "26", "Amount"]
    assert (out[1].block, out[1].par, out[1].line) == (2, 1, 1)  # on its label's line
    # nothing beside it: it takes the place of what was read there
    out = put_boxed([junk, other], boxed, [comb])
    assert [w.text for w in out] == ["26", "Amount"] and out[0].block == 7
    # nothing at all: a block of its own
    out = put_boxed([other], boxed, [comb])
    assert [w.text for w in out] == ["Amount", "26"] and out[1].block == 4


class _BlindEngine(FakeEngine):
    """Reads nothing."""

    def recognize(self, image, languages, dpi=None):  # type: ignore[no-untyped-def]
        return []


def test_a_row_whose_reading_fails_keeps_the_page_reading() -> None:
    image, both = _cells("12 4    ")
    x, y, w, h = both.box
    comb = Comb(both.cells[:4], (x, y, w // 2, h), ())
    empty = Comb(both.cells[4:], (x + w // 2, y, w // 2, h), ())
    words, done = read_combs(_BlindEngine(), image, [comb, empty], "eng", 200)
    assert words == [] and done == [empty]  # the empty row's "reading" was its walls
    page = [OcrWord("12", 20, 20, 60, 40, 55.0, 1, 1, 1, 1)]
    assert put_boxed(page, words, done) == page


def _values(form: BoxForm, page: PageImage, engine) -> tuple[list[str], set[str], list[str]]:
    result = process_page(page, engine, PipelineOptions(languages="eng"))
    lines = [line for line in build_document([result], 70).plain_text().splitlines()
             if line.strip()]
    return result.steps, {w.text for w in result.ocr.words}, lines


@pytest.mark.ocr
@pytest.mark.parametrize("copy", ["scan", "chat", "photo"])
def test_digits_in_boxes_are_read_exactly(engine, copy: str) -> None:
    form = render_box_form(dpi=300 if copy == "scan" else 220)
    if copy == "scan":
        page = PageImage(form.image, 300, 0)
    elif copy == "chat":  # shrunk to 90 DPI, no resolution recorded
        page = PageImage(shrunk(form, 90), None, 0)
    else:  # a phone photo at an angle on a wire rack
        size = (2100, 2800)
        page = PageImage(photograph(form.image, tilted_corners(*size), size).image, None, 0)
    steps, words, lines = _values(form, page, engine)
    assert "boxes:14" in steps
    for row in form.rows:
        assert all(word in words for word in row.words), (row.label, row.words)
        if row.words:  # on its label's line, in order (the dashes printed between the
            # groups may be read too: they are on the paper)
            line = next(line for line in lines
                        if " ".join(row.words) in line.replace(" - ", " "))
            assert line.split()[0].startswith(row.label.split()[0]), line
    assert not [w for w in words if "|" in w], "box walls read as |"


@pytest.mark.ocr
def test_without_the_box_step_the_walls_spoil_the_digits(engine) -> None:
    """The reason for the step: read as they are, box walls come out as | [ ] 1."""
    form = render_box_form(dpi=300)
    result = process_page(PageImage(form.image, 300, 0), engine,
                          PipelineOptions(languages="eng", clean_forms=False))
    words = {w.text for w in result.ocr.words}
    assert sum(word in words for row in form.rows[:6] for word in row.words) <= 3
