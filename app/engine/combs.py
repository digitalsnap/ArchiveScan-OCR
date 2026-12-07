"""Rows of little boxes, one character in each: a TIN, a date, a ZIP code on a tax form.

The OCR engine reads the walls between the boxes as ``|``, ``1``, ``l`` or ``)`` and loses
digits that sit next to them. A row of boxes is found from its bottom edge: walls and short
ticks stand on it, evenly spaced, and the boxes they close have a top edge too. Tall walls
close a box; short ticks rising from the bottom divide one box into cells. Each cell is about
as wide as the row is tall.

The walls and edges are painted white in the OCR image, so the page reading does not turn
them into letters. Then the characters are cut out of their cells and set side by side, as
ordinary print (:func:`squeeze`), and read again: a run of filled cells is one word, and an
empty cell between filled ones is a space. A word whose character count differs from the
number of filled cells it came from is marked unsure.

Lengths are in inches and converted with the page's resolution.
"""

from __future__ import annotations

import dataclasses
import itertools
from dataclasses import dataclass

import cv2
import numpy as np

from app.engine.ocr.base import OcrWord
from app.engine.preprocess import adaptive_threshold, to_gray

EDGE_MIN = 0.15        # a box's top or bottom edge is a line at least this long...
EDGE_THICK = 0.06      # ... and at most this thick
WALL_THICK = 0.035     # a wall or tick is at most this thick
TICK_MIN = 0.03        # ... and at least this tall
WALL_EDGE = 0.2        # a column beside a wall with this share of ink is its soft edge
TICK_BAND = 0.02       # walls are looked for in this band right above a bottom edge
ROW_TALL = (0.08, 0.5)  # a row of boxes is this tall
CELL_WIDE = (0.4, 1.6)  # row heights: each cell is this wide
FULL_WALL = 0.8        # share of the row's height: a wall this tall closes a box
ON_GRID = 0.2          # share of a cell: a tick this close to where a wall belongs is one
TOP_COVER = 0.9        # the top edge covers at least this share of a box
TOP_TOUCH = 0.007      # ... and the walls on either side end on it, give or take this
PAD = 0.005            # painted this far around each wall and edge (soft grey edges)
INK_TALL = 0.3         # share of a cell: ink this tall, or this wide...
INK_SHARE = 0.02       # ... and covering this share of the cell, is a character
GAP = 0.15             # row heights between squeezed characters
SPACE = 0.7            # row heights for an empty cell between filled ones
MISCOUNT_CONF = 40.0   # a word with more or fewer characters than its cells, at most this sure

Box = tuple[int, int, int, int]  # x, y, width, height in image pixels


@dataclass(frozen=True)
class Comb:
    """One row of boxes: each cell from wall to wall (inside the top and bottom edges), left
    to right, the whole row, and its walls and edges."""

    cells: tuple[Box, ...]
    box: Box
    frame: tuple[Box, ...]


@dataclass(frozen=True)
class _Wall:
    x0: int
    x1: int      # one past the last column
    height: int  # from the bottom edge up

    @property
    def centre(self) -> float:
        return (self.x0 + self.x1) / 2


_Box = tuple[list[_Wall], list[Box]]  # one box: its walls (left, ticks, right), top edges


def _px(inches: float, dpi: int, least: int = 1) -> int:
    return max(least, round(inches * dpi))


def find_combs(image: np.ndarray, dpi: int) -> list[Comb]:
    """Rows of boxes on a page (the OCR image, black on white), top to bottom."""
    gray = to_gray(image)
    binary = gray if bool(np.isin(gray[::7, ::7], (0, 255)).all()) else adaptive_threshold(gray)
    ink = np.where(binary < 128, 255, 0).astype(np.uint8)
    edges = _edges(ink, dpi)
    combs: list[Comb] = []
    for edge in edges:
        for comb in _rows_on(ink, edge, edges, dpi):
            if not any(_overlaps(comb.box, other.box) for other in combs):
                combs.append(comb)
    return sorted(combs, key=lambda c: (c.box[1], c.box[0]))


def _edges(ink: np.ndarray, dpi: int) -> list[Box]:
    """Horizontal lines long enough to be the edge of a row of boxes."""
    k = _px(EDGE_MIN, dpi, 10)
    lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT,
                                                                            (k, 1)))
    count, _, stats, _ = cv2.connectedComponentsWithStats(lines, connectivity=8)
    thick = _px(EDGE_THICK, dpi, 3)
    return [(int(x), int(y), int(w), int(h)) for x, y, w, h, _ in stats[1:count]
            if w >= k and h <= thick]


def _walls(ink: np.ndarray, edge: Box, dpi: int) -> list[_Wall]:
    """Thin upright strokes standing on a bottom edge, left to right."""
    band = _px(TICK_BAND, dpi, 3)
    thick, least = _px(WALL_THICK, dpi, 2), _px(TICK_MIN, dpi, 3)
    y = edge[1]
    x = max(0, edge[0] - thick)  # a wall at the very end of the edge may stand past it
    w = min(ink.shape[1], edge[0] + edge[2] + thick) - x
    if y - 1 - band < 0:
        return []
    share = ink[y - 1 - band:y - 1, x:x + w].mean(axis=0) / 255
    columns = share > 0.6
    walls = []
    c = 0
    while c < w:
        if not columns[c]:
            c += 1
            continue
        start = c
        while c < w and columns[c]:
            c += 1
        if c - start > thick:
            continue
        mid = x + (start + c) // 2
        row = y - 1
        while row > 0 and ink[row, max(0, mid - 1):mid + 2].any():
            row -= 1
        if y - 1 - row < least:
            continue
        # its soft edges too: columns partly inked beside it
        left, right = start, c
        while left > 0 and start - left < 2 and share[left - 1] > WALL_EDGE:
            left -= 1
        while right < w and right - c < 2 and share[right] > WALL_EDGE:
            right += 1
        walls.append(_Wall(x + left, x + right, y - 1 - row))
    return walls


def _rows_on(ink: np.ndarray, edge: Box, edges: list[Box], dpi: int) -> list[Comb]:
    """The rows of boxes whose bottom edge is ``edge``."""
    walls = [w for w in _walls(ink, edge, dpi) if w.height <= _px(ROW_TALL[1], dpi)]
    if len(walls) < 2:
        return []
    tallest = max(w.height for w in walls)
    tall = sorted(w.height for w in walls if w.height >= FULL_WALL * tallest)
    height = tall[len(tall) // 2]
    if height < _px(ROW_TALL[0], dpi):
        return []
    y = edge[1]
    above = [e for e in edges if e[1] < y and e[0] < edge[0] + edge[2] and edge[0] < e[0] + e[2]]
    touch = _px(TOP_TOUCH, dpi, 2)
    full = [w for w in walls if w.height >= FULL_WALL * height]
    boxes: list[_Box] = []
    for left, right in itertools.pairwise(full):
        grid = _grid(left, right, [w for w in walls if left.x1 <= w.x0 and w.x1 <= right.x0],
                     height)
        tops = [e for e in above if any(e[1] - touch <= y - w.height <= e[1] + e[3] + touch
                                        for w in (left, right))]
        if grid is None or not _covered(tops, left.centre, right.centre):
            continue  # not a box: the gap between two boxes, or strokes on a line
        boxes.append((grid, tops))
    combs = []
    for chain in _side_by_side(boxes):
        # in a row of boxes divided by ticks, a plain box between them only separates
        # groups (the shaded dash cell of a TIN): it is erased, not read as a character
        ticked = any(len(grid) > 2 for grid, _ in chain)
        runs: list[list[_Box]] = [[]]
        spare: list[_Box] = []
        for box in chain:
            if ticked and len(box[0]) == 2:
                spare.append(box)
                runs.append([])
            else:
                runs[-1].append(box)
        found = [comb for run in runs if run and (comb := _comb(run, edge)) is not None
                 and _one_each(ink, comb)]
        if found and spare:
            extra = tuple(f for box in spare for f in _frame_of(box, edge))
            found[0] = dataclasses.replace(found[0], frame=found[0].frame + extra)
        combs += found
    return combs


def _side_by_side(boxes: list[_Box]) -> list[list[_Box]]:
    """Boxes grouped into runs that share walls."""
    chains: list[list[_Box]] = []
    for box in boxes:
        if chains and chains[-1][-1][0][-1] is box[0][0]:
            chains[-1].append(box)
        else:
            chains.append([box])
    return chains


def _frame_of(box: _Box, edge: Box) -> list[Box]:
    """A box's walls and edges, to paint white."""
    grid, tops = box
    y = edge[1]
    x0, x1 = grid[0].x0, grid[-1].x1
    frame = [(w.x0, y - w.height, w.x1 - w.x0, w.height) for w in grid]
    frame += [(max(x0, t[0]), t[1], min(x1, t[0] + t[2]) - max(x0, t[0]), t[3]) for t in tops]
    frame.append((x0, y, x1 - x0, edge[3]))
    return frame


def _comb(boxes: list[_Box], edge: Box) -> Comb | None:
    """One row of boxes side by side, or None for a lone box with one cell (a tick box)."""
    grid = boxes[0][0] + [w for g, _ in boxes[1:] for w in g[1:]]
    if len(grid) < 3:
        return None
    tops = list(dict.fromkeys(t for _, ts in boxes for t in ts))
    y, bottom = edge[1], edge[1] + edge[3]
    x0, x1 = grid[0].x0, grid[-1].x1
    inside = max(t[1] + t[3] for t in tops)
    cells = tuple((round(a.centre), inside, round(b.centre) - round(a.centre), y - inside)
                  for a, b in itertools.pairwise(grid))
    top_y = min(min(t[1] for t in tops), y - max(w.height for w in grid))
    frame = tuple(f for box in boxes for f in _frame_of(box, edge))
    return Comb(cells, (x0, top_y, x1 - x0, bottom - top_y), frame)


def _one_each(ink: np.ndarray, comb: Comb) -> bool:
    """False when a cell holds characters side by side: a small table of numbers (``95``,
    ``100``), not a row of boxes for one character each."""
    for x, y, w, h in comb.cells:
        inner = ink[y:y + h, x + w // 8:x + w - w // 8]  # off the walls
        count, _, stats, _ = cv2.connectedComponentsWithStats(inner, connectivity=8)
        spans = sorted((int(s[0]), int(s[0] + s[2])) for s in stats[1:count]
                       if s[3] >= INK_TALL * h)
        pieces, reach = 0, -1
        for start, end in spans:
            pieces += start >= reach
            reach = max(reach, end)
        if pieces > 1:
            return False
    return True


def _grid(left: _Wall, right: _Wall, inner: list[_Wall], height: int) -> list[_Wall] | None:
    """The walls of one box divided into equal cells by ticks: ``left``, the ticks on the
    grid, ``right``. The most cells whose every dividing tick is there. None when the cells
    cannot be about as wide as the row is tall."""
    span = right.centre - left.centre
    least, most = CELL_WIDE[0] * height, CELL_WIDE[1] * height
    best: list[_Wall] | None = [left, right] if least <= span <= most else None
    for k in range(2, int(span / least) + 1):
        pitch = span / k
        if not least <= pitch <= most:
            continue
        found = []
        for i in range(1, k):
            want = left.centre + i * pitch
            near = [w for w in inner if abs(w.centre - want) <= ON_GRID * pitch]
            if not near:
                break
            found.append(min(near, key=lambda w, want=want: abs(w.centre - want)))
        else:
            best = [left, *found, right]
    return best


def _covered(tops: list[Box], x0: float, x1: float) -> bool:
    """True if top edges run above at least TOP_COVER of the stretch from x0 to x1."""
    spans = sorted((max(x0, t[0]), min(x1, t[0] + t[2])) for t in tops)
    covered, reach = 0.0, x0
    for start, end in spans:
        start = max(start, reach)
        if end > start:
            covered += end - start
            reach = end
    return covered >= TOP_COVER * (x1 - x0)


def _overlaps(a: Box, b: Box) -> bool:
    return (a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
            and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])


def erase_combs(image: np.ndarray, combs: list[Comb], dpi: int) -> np.ndarray:
    """Copy of the OCR image with the walls and edges of the rows of boxes painted white.
    The characters in the boxes stay."""
    if not combs:
        return image
    out = image.copy()
    pad = _px(PAD, dpi)
    for comb in combs:
        for x, y, w, h in comb.frame:
            out[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad] = 255
    return out


def squeeze(image: np.ndarray, comb: Comb) -> tuple[np.ndarray, list[tuple[int, int, int]]]:
    """The characters of a row of boxes set side by side like ordinary print.

    Returns the image (white where nothing is) and, for each filled cell, its index and
    where it went: (cell, first column, one past its last column). Specks a wall left behind
    are not characters.
    """
    image = to_gray(image)
    height = max(h for _, _, _, h in comb.cells)
    gap, space = _gap(comb), round(SPACE * height)
    pieces: list[np.ndarray | None] = []
    for x, y, w, h in comb.cells:
        cell = image[y:y + h, x:x + w]
        pieces.append(_character(cell, height))
    margin = gap * 2
    width = margin * 2 + sum(p.shape[1] + gap for p in pieces if p is not None) \
        + space * len(pieces)
    out = np.full((height + 2 * margin, width), 255, np.uint8)
    places: list[tuple[int, int, int]] = []
    at = margin
    for index, piece in enumerate(pieces):
        if piece is None:
            if places:
                at += space
            continue
        out[margin:margin + piece.shape[0], at:at + piece.shape[1]] = piece
        places.append((index, at, at + piece.shape[1]))
        at += piece.shape[1] + gap
    return out[:, :max(at + margin, 1)], places


def _character(cell: np.ndarray, height: int) -> np.ndarray | None:
    """The ink of one cell trimmed left and right (full height kept, so characters keep their
    place on the line), or None when the cell holds no character."""
    h, w = cell.shape
    if h == 0 or w == 0:
        return None
    ink = (cell < 128).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    keep = np.zeros(count, bool)
    for i in range(1, count):
        cw, ch, area = stats[i][2], stats[i][3], stats[i][4]
        keep[i] = (ch >= INK_TALL * h or cw >= INK_TALL * w) and area >= INK_SHARE * h * w
    if not keep.any():
        return None
    mask = keep[labels]
    xs = np.nonzero(mask.any(axis=0))[0]
    x0, x1 = int(xs[0]), int(xs[-1]) + 1
    out = np.full((height, x1 - x0), 255, np.uint8)
    out[:h][mask[:, x0:x1]] = 0
    return out


def _gap(comb: Comb) -> int:
    """Pixels between two characters set side by side."""
    return max(2, round(GAP * max(h for _, _, _, h in comb.cells)))


def comb_words(comb: Comb, read: list[OcrWord],
               places: list[tuple[int, int, int]]) -> list[OcrWord]:
    """The words of a row of boxes, placed on the page: one per run of filled cells, its
    letters joined without spaces. ``read`` are the words read from :func:`squeeze`'s image,
    ``places`` where each filled cell went in it."""
    gap = _gap(comb)
    runs: list[list[tuple[int, int, int]]] = []
    for place in places:
        if runs and runs[-1][-1][0] == place[0] - 1:
            runs[-1].append(place)
        else:
            runs.append([place])
    words = []
    for run in runs:
        lo, hi = run[0][1] - gap / 2, run[-1][2] + gap / 2
        found = sorted((w for w in read if lo <= w.center[0] <= hi), key=lambda w: w.left)
        text = "".join("".join(w.text.split()) for w in found)
        if not text:
            continue
        conf = min(w.conf for w in found)
        if len(text) != len(run):
            conf = min(conf, MISCOUNT_CONF)
        first, last = comb.cells[run[0][0]], comb.cells[run[-1][0]]
        top = min(c[1] for c in comb.cells)
        bottom = max(c[1] + c[3] for c in comb.cells)
        words.append(OcrWord(text, first[0], top, last[0] + last[2] - first[0], bottom - top,
                             conf))
    return words
