"""Find blank pages: the empty backs of two-sided scans.

A page is blank when, away from its edges, nothing is printed or written on it: no mark
taller than ``MIN_MARK_HEIGHT`` or wider than ``MIN_MARK_WIDTH``, and hardly any ink at all.
Ink is what is clearly darker than the paper around it (``INK_DARKER``), so the faint print
showing through thin paper, a grey or yellowed sheet and uneven light do not count. The
narrow outer margin is not looked at: that is where scanner edge shadows are. Filing holes
are paper too: a round, filled spot of a hole's size (``HOLE_MM``) close to an edge
(``HOLE_EDGE_MM``), dark or grey depending on what was behind the page. Anything else
further in (a staple, a dot of ink) keeps the page, like print does.

The rule is cautious on purpose. A page with only a page number, a signature, a stamp or a
short note is not blank, and is read as usual: a blank page read by mistake costs a few
seconds, a page skipped by mistake loses what is on it.
"""

from __future__ import annotations

import cv2
import numpy as np

CHECK_DPI = 100          # the page is looked at this small
MARGIN = 0.02            # share of each side left out (print can come close to it)
INK_DARKER = 0.70        # ink: darker than 70% of the paper's brightness around it ...
INK_LEVELS = 40          # ... and at least this many grey levels darker
SPECK_MM = 0.4           # dust and specks smaller than this are ignored
MIN_MARK_HEIGHT = 1.0    # mm: a mark this tall is print or writing (a letter is taller)
MIN_MARK_WIDTH = 3.0     # mm: a mark this wide is a rule, a stroke or a line
MAX_INK_SHARE = 0.0005   # of the page inside the margin
HOLE_MM = (4.0, 9.0)     # filing holes: 5.5-6.5 mm (ISO 838, US three-hole), 8 mm (two-hole)
HOLE_EDGE_MM = 25.0      # their centre this close to an edge (ISO 838: 12 mm)
HOLE_FILL = (0.82, 1.12) # ink / the disc that fits the mark's box: round and filled
HOLE_ASPECT = 1.25       # at most this much longer one way than the other


def is_blank(gray: np.ndarray, dpi: int | None) -> bool:
    """Whether a page (grey, ``dpi`` dots per inch) has nothing printed or written on it."""
    if gray.ndim != 2 or min(gray.shape) < 20:
        return False
    dpi = dpi or 300
    scale = min(1.0, CHECK_DPI / dpi)
    small = gray if scale >= 1 else cv2.resize(gray, None, fx=scale, fy=scale,
                                               interpolation=cv2.INTER_AREA)
    per_mm = dpi * scale / 25.4
    kernel = max(15, round(10 * per_mm)) | 1  # 10 mm: wider than any stroke
    paper = cv2.medianBlur(small, min(kernel, 255))
    page = small.astype(np.int16)
    around = paper.astype(np.int16)
    ink = (page < around * INK_DARKER) & (around - page >= INK_LEVELS)
    height, width = ink.shape
    my, mx = int(height * MARGIN), int(width * MARGIN)
    inner = np.zeros_like(ink)
    inner[my:height - my, mx:width - mx] = ink[my:height - my, mx:width - mx]
    count, _, stats, centres = cv2.connectedComponentsWithStats(inner.astype(np.uint8), 8)
    total = 0
    for label in range(1, count):
        w, h, area = (int(stats[label, cv2.CC_STAT_WIDTH]), int(stats[label, cv2.CC_STAT_HEIGHT]),
                      int(stats[label, cv2.CC_STAT_AREA]))
        if max(w, h) < SPECK_MM * per_mm:
            continue
        cx, cy = centres[label]
        if _is_hole(w, h, area, min(cx, cy, width - cx, height - cy), per_mm):
            continue
        if h >= MIN_MARK_HEIGHT * per_mm or w >= MIN_MARK_WIDTH * per_mm:
            return False
        total += area
    looked_at = max(1, (height - 2 * my) * (width - 2 * mx))
    return total / looked_at < MAX_INK_SHARE


def _is_hole(w: int, h: int, area: int, from_edge: float, per_mm: float) -> bool:
    """Whether a mark is a filing hole: round, filled, a hole's size, near an edge."""
    low, high = HOLE_MM[0] * per_mm, HOLE_MM[1] * per_mm
    if not (low <= w <= high and low <= h <= high) or max(w, h) > HOLE_ASPECT * min(w, h):
        return False
    fill = area / (np.pi / 4 * w * h)
    return HOLE_FILL[0] <= fill <= HOLE_FILL[1] and from_edge <= HOLE_EDGE_MM * per_mm
