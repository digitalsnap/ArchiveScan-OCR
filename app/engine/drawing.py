"""Lines, boxes and dark bars of a form page, traced so they can be drawn as printed.

Dotted fill-in lines become tab leaders (:mod:`app.engine.layout`). Everything else long and
thin that is not text (section rules, the box for an ID photo, the rounded corners of a frame)
and the dark heading bars are traced here as outlines in page pixels; the Word file and the
Review screen draw them behind the text where they are on the paper.

Lines are found on the greyscale page, not on the black-and-white OCR image: a faint grey rule
breaks up into dashes there. Strokes count as a line only when they are thin and run straight
(or curve a little at a corner), or go round a box; handwriting winds too much to count.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np

Box = tuple[int, int, int, int]  # x, y, width, height
Point = tuple[int, int]

INK = "2B2418"        # lines and bars are drawn in the program's dark ink
LINE_CONTRAST = 0.3   # darker than the paper around it by this share: printed ink
LOCAL = 0.08          # inches: the paper around a line is measured over this width
DOT = (0.1, 0.04)     # inches: marks no larger than this are dots (of a dotted line) or specks
MEND = 0.01           # inches: breaks this small in a thin line are mended first
BRIDGE = 0.05         # inches: gaps this small in a faint line are closed
LINE_MIN = 0.25       # inches: shorter strokes are letters or specks
LINE_THICK = 0.05     # inches: a printed line is at most this thick
LONG = 8.0            # a line's box is at least this many times as long as it is wide...
WINDING = 1.6         # ... and the line at most this many times as long as its box
HOLE = 0.2            # a box: the space inside is at least this share of its outline's box
EDGE = 0.15           # inches: lines this close to the photo's edge are its shadow
PAD = 0.015           # inches kept clear around words and pictures
ON_LINE = 0.5         # share of a fill-in line along a drawn line: it is that line or its
BESIDE = 0.06         # shadow (within this many inches of it), not a line to fill in
TRACE = 0.005         # inches: an outline follows the printed edge this closely


@dataclass(frozen=True)
class Drawn:
    """Something printed that is drawn, not written: closed outlines in page pixels (the
    first the outer edge, any others holes in it)."""

    paths: tuple[tuple[Point, ...], ...]
    kind: str = "line"  # "line" (rules, boxes, frames) or "bar" (a dark heading bar)

    @property
    def box(self) -> Box:
        xs = [x for path in self.paths for x, _ in path]
        ys = [y for path in self.paths for _, y in path]
        return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def _px(inches: float, dpi: int, least: int = 1) -> int:
    return max(least, round(inches * dpi))


def _ellipse(size: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def trace(mask: np.ndarray, dpi: int, offset: Point = (0, 0), kind: str = "line") -> list[Drawn]:
    """The shapes in ``mask`` (true inside) as outlines, ``offset`` added to every point."""
    contours, hierarchy = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP,
                                           cv2.CHAIN_APPROX_NONE)
    if hierarchy is None:
        return []
    links = hierarchy[0]
    least_hole = _px(0.02, dpi) ** 2
    epsilon = max(0.5, TRACE * dpi)
    ox, oy = offset

    def path(contour: np.ndarray) -> tuple[Point, ...]:
        simple = cv2.approxPolyDP(contour, epsilon, True).reshape(-1, 2)
        return tuple((int(x) + ox, int(y) + oy) for x, y in simple)

    shapes = []
    for n, contour in enumerate(contours):
        if links[n][3] != -1 or len(contour) < 3:
            continue  # holes are taken with the outline around them
        holes = []
        child = links[n][2]
        while child != -1:
            if cv2.contourArea(contours[child]) >= least_hole:
                holes.append(path(contours[child]))
            child = links[child][0]
        outer = path(contour)
        if len(outer) >= 3:
            shapes.append(Drawn((outer, *(h for h in holes if len(h) >= 3)), kind))
    return shapes


def trace_lines(gray: np.ndarray, dpi: int, keep_out: Sequence[Box] = (),
                bars: Sequence[Drawn] = ()) -> tuple[list[Drawn], np.ndarray]:
    """Rules, boxes and frame lines of a form page, and a mask that is true on them.

    ``keep_out`` holds words, tables and pictures (not lines); ``bars`` the dark bars, which
    are drawn on their own.
    """
    height, width = gray.shape
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, _ellipse(_px(LOCAL, dpi, 3) | 1))
    paper = paper.astype(np.float32)
    ink = (paper - gray > LINE_CONTRAST * np.maximum(paper, 1.0)).astype(np.uint8) * 255
    clear = np.zeros_like(ink)
    pad = _px(PAD, dpi)
    for x, y, w, h in keep_out:
        clear[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad] = 255
    for bar in bars:
        outline = [np.array(bar.paths[0], np.int32)]
        cv2.fillPoly(clear, outline, 255)
        cv2.polylines(clear, outline, True, 255, 2 * pad + 1)
    ink[clear > 0] = 0
    # dots of a dotted line and specks go before gaps are closed, so they do not join up;
    # a faint line broken by a pixel or two is first made whole, so it is not taken for dots
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, _ellipse(_px(MEND, dpi, 3) | 1))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    dots = (stats[:, 2] <= _px(DOT[0], dpi)) & (stats[:, 3] <= _px(DOT[1], dpi))
    dots[0] = False
    ink[dots[labels]] = 0
    # gaps in a faint line are closed along it (a round brush cannot bridge a thin line)
    reach = _px(BRIDGE, dpi, 3) | 1
    ink = np.maximum(cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((1, reach), np.uint8)),
                     cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((reach, 1), np.uint8)))

    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    shapes: list[Drawn] = []
    lines = np.zeros((height, width), bool)
    edge, least, thick = _px(EDGE, dpi), _px(LINE_MIN, dpi), _px(LINE_THICK, dpi)
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        long_side, short_side = max(w, h), min(w, h)
        if long_side < least:
            continue
        if y + h <= edge or y >= height - edge or x + w <= edge or x >= width - edge:
            continue  # the shadow along the photo's edge
        piece = labels[y:y + h, x:x + w] == i
        contours, hierarchy = cv2.findContours(piece.astype(np.uint8), cv2.RETR_CCOMP,
                                               cv2.CHAIN_APPROX_SIMPLE)
        outline = sum(cv2.arcLength(c, True) for c in contours)
        if 2 * area / max(outline, 1.0) > thick:
            continue  # a blot, not a line
        hole = max((cv2.contourArea(c) for c, link in zip(contours, hierarchy[0], strict=True)
                    if link[3] != -1), default=0.0)
        boxed = hole >= HOLE * w * h and short_side >= least
        straight = long_side >= LONG * max(short_side, 1) and outline / 2 <= WINDING * long_side
        if not (boxed or straight):
            continue
        shapes += trace(piece, dpi, (x, y))
        lines[y:y + h, x:x + w] |= piece
    return shapes, lines


def off_drawn(fill_lines: Sequence[Box], lines: np.ndarray, dpi: int) -> list[Box]:
    """The fill-in lines that are not part of a drawn line or right beside one (a solid rule
    is drawn as it is; dashes along it are its shadow or a doubled edge)."""
    kept = []
    near = _px(BESIDE, dpi)
    for x, y, w, h in fill_lines:
        middle = min(lines.shape[0] - 1, y + h // 2)
        band = lines[max(0, middle - near):middle + near + 1, x:x + w].any(axis=0)
        if band.size == 0 or band.mean() < ON_LINE:
            kept.append((x, y, w, h))
    return kept
