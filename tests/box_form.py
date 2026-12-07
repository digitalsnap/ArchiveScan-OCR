"""A synthetic form with rows of little boxes, one character in each, for the box tests.

Drawn here in the style of Philippine tax forms: a box divided into cells by short ticks
rising from its bottom edge, groups of boxes with a dash (or a shaded dash cell) between
them, a date whose groups share full walls, a name in a row of separate squares, and an
empty row. Also things that are not rows of boxes: a tick box, a ruled table, a small
ruled grid of two- and three-digit numbers and a name written on an underline. Every value
is made up.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from tests.form_photo import font

CELL = 0.17   # inches: one cell's width
TALL = 0.2    # inches: a row of boxes' height
TICK = 0.4    # share of the height: short ticks
LINE = 0.01   # inches: line thickness


@dataclass
class BoxRow:
    """One row of boxes as drawn: its words (one per run of filled cells) and cells."""

    label: str
    words: list[str]
    cells: int                       # cells in each group, summed
    box: tuple[int, int, int, int]   # x0, y0, x1, y1 of all its groups


@dataclass
class BoxForm:
    image: np.ndarray  # uint8 grayscale
    dpi: int
    rows: list[BoxRow] = field(default_factory=list)
    others: list[tuple[int, int, int, int]] = field(default_factory=list)  # not rows of boxes


def _px(inches: float, dpi: int) -> int:
    return max(1, round(inches * dpi))


def _group(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, dpi: int,
           full: frozenset[int] = frozenset(), squares: bool = False) -> int:
    """One box of ``len(text)`` cells at (x, y), a character (or a space) in each cell.
    Walls before the cells in ``full`` (or all of them, for ``squares``) are full height;
    the others are short ticks. Returns the right edge."""
    cell, tall, line = _px(CELL, dpi), _px(TALL, dpi), _px(LINE, dpi)
    right = x + cell * len(text)
    draw.rectangle((x, y, right, y + tall), outline=0, width=line)
    face = font(round(0.15 * dpi))
    for i, ch in enumerate(text):
        left = x + i * cell
        if i:
            top = y if squares or i in full else y + tall - round(TICK * tall)
            draw.rectangle((left, top, left + line - 1, y + tall), fill=0)
        if ch != " ":
            draw.text((left + cell / 2, y + tall / 2), ch, font=face, fill=0, anchor="mm")
    return right


def render_box_form(dpi: int = 200) -> BoxForm:
    """The page (Letter) with its rows of boxes, top to bottom."""
    width, height = round(8.5 * dpi), round(11 * dpi)
    page = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(page)
    label = font(round(0.13 * dpi))
    form = BoxForm(np.zeros(0), dpi)
    left, value_x = _px(0.6, dpi), _px(2.6, dpi)
    step = _px(0.55, dpi)
    y = _px(0.8, dpi)
    draw.text((left, y - _px(0.45, dpi)), "CERTIFICATE OF MADE-UP VALUES", font=label, fill=0)

    def row(name: str, groups: list[str], words: list[str], *, between: str = "",
            full: frozenset[int] = frozenset(), squares: bool = False) -> None:
        nonlocal y
        draw.text((left, y + _px(0.03, dpi)), name, font=label, fill=0)
        x = value_x
        cell = _px(CELL, dpi)
        for n, text in enumerate(groups):
            if n:
                if between == "shaded":  # a grey cell holding the dash, as on BIR forms
                    draw.rectangle((x, y, x + cell, y + _px(TALL, dpi)), fill=200,
                                   outline=0, width=_px(LINE, dpi))
                draw.text((x + cell / 2, y + _px(TALL, dpi) / 2), "-", font=label, fill=0,
                          anchor="mm")
                x += cell
            x = _group(draw, x, y, text, dpi, full, squares)
        form.rows.append(BoxRow(name, words, sum(len(g) for g in groups),
                                (value_x, y, x, y + _px(TALL, dpi))))
        y += step

    row("1 For the Year (YYYY)", ["2024"], ["2024"])
    row("3 TIN", ["123", "456", "789", "00000"], ["123", "456", "789", "00000"])
    row("4 RDO Code", ["081"], ["081"])
    row("7 Date of Birth", ["07141990"], ["07141990"], full=frozenset({2, 4}))
    row("8 ZIP Code", ["4500"], ["4500"])
    row("12 Employer TIN", ["908", "765", "432", "00000"], ["908", "765", "432", "00000"],
        between="shaded")
    row("13 Surname", ["DELA CRUZ"], ["DELA", "CRUZ"], squares=True)
    row("14 Contact Number", [" " * 11], [])

    # not rows of boxes: a tick box, a ruled table, a name written on an underline
    box = _px(0.17, dpi)
    draw.rectangle((value_x, y, value_x + box, y + box), outline=0, width=_px(LINE, dpi))
    draw.text((value_x + box / 2, y + box / 2), "X", font=label, fill=0, anchor="mm")
    draw.text((value_x + box + _px(0.1, dpi), y), "Main Employer", font=label, fill=0)
    form.others.append((value_x, y, value_x + _px(2, dpi), y + box))
    y += step
    columns = [value_x, value_x + _px(1.6, dpi), value_x + _px(3.2, dpi), value_x + _px(4.4, dpi)]
    rows = [y, y + _px(0.3, dpi), y + _px(0.6, dpi)]
    for x in columns:
        draw.rectangle((x, rows[0], x + _px(LINE, dpi) - 1, rows[-1]), fill=0)
    for r in rows:
        draw.rectangle((columns[0], r, columns[-1], r + _px(LINE, dpi) - 1), fill=0)
    for r, texts in zip(rows, (("Basic Salary", "12,000.00", "PHP"),
                               ("Overtime Pay", "1,500.00", "PHP")), strict=False):
        for x, text in zip(columns, texts, strict=False):
            draw.text((x + _px(0.08, dpi), r + _px(0.07, dpi)), text, font=label, fill=0)
    form.others.append((columns[0], rows[0], columns[-1], rows[-1]))
    y = rows[-1] + step
    # a small ruled grid of numbers: cells the size of boxes, but two or three digits in each
    cell, tall = _px(0.3, dpi), _px(0.25, dpi)
    for i, score in enumerate(("95", "88", "100", "79", "91")):
        x = value_x + i * cell
        draw.rectangle((x, y, x + cell, y + tall), outline=0, width=_px(LINE, dpi))
        draw.text((x + cell / 2, y + tall / 2), score, font=font(round(0.12 * dpi)), fill=0,
                  anchor="mm")
    form.others.append((value_x, y, value_x + 5 * cell, y + tall))
    y += step
    under = y + _px(0.2, dpi)
    draw.text((value_x + _px(0.3, dpi), under), "JUAN M. DELA CRUZ", font=label, fill=0,
              anchor="ls")
    draw.rectangle((value_x, under, value_x + _px(3, dpi), under + _px(LINE, dpi)), fill=0)
    form.others.append((value_x, y, value_x + _px(3, dpi), under + _px(LINE, dpi)))
    form.image = np.asarray(page).copy()
    return form


def shrunk(form: BoxForm, dpi: int) -> np.ndarray:
    """The page shrunk to ``dpi``, as a chat app sends it (no resolution recorded)."""
    import cv2

    scale = dpi / form.dpi
    return cv2.resize(form.image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
