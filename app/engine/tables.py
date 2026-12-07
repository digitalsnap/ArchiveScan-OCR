"""Detect simple ruled tables (full grid lines) with OpenCV morphology.

Only tables drawn with visible horizontal and vertical rules are found; borderless or
merged-cell tables fall back to normal paragraphs.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from app.engine.paper import even_light
from app.engine.preprocess import text_mask


@dataclass(frozen=True)
class TableRegion:
    """A ruled table: outer box plus y positions of row rules and x positions of column rules."""

    left: int
    top: int
    width: int
    height: int
    row_edges: tuple[int, ...]
    col_edges: tuple[int, ...]

    @property
    def rows(self) -> int:
        """Number of rows."""
        return len(self.row_edges) - 1

    @property
    def cols(self) -> int:
        """Number of columns."""
        return len(self.col_edges) - 1

    def contains(self, x: float, y: float) -> bool:
        """True when the point lies inside the table's outer box."""
        return (self.left <= x <= self.left + self.width
                and self.top <= y <= self.top + self.height)

    def cell_of(self, x: float, y: float) -> tuple[int, int] | None:
        """(row, col) of the cell that contains the point, or None if outside."""
        row = _bucket(self.row_edges, y)
        col = _bucket(self.col_edges, x)
        if row is None or col is None:
            return None
        return row, col


def _bucket(edges: tuple[int, ...], value: float) -> int | None:
    for i in range(len(edges) - 1):
        if edges[i] <= value < edges[i + 1]:
            return i
    return None


def _line_positions(profile: np.ndarray, min_value: float) -> list[int]:
    """Centres of runs where a projection profile exceeds ``min_value``."""
    positions: list[int] = []
    start = None
    for i, value in enumerate(profile):
        if value >= min_value and start is None:
            start = i
        elif value < min_value and start is not None:
            positions.append((start + i - 1) // 2)
            start = None
    if start is not None:
        positions.append((start + len(profile) - 1) // 2)
    return positions


def rule_masks(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Masks of long horizontal and vertical strokes (table rules)."""
    evened = even_light(gray)  # a shadow on a photo is not a thick rule
    mask = text_mask(gray if evened is None else evened)
    h, w = mask.shape
    # Kernels must be longer than any glyph stroke (a 16 pt capital is ~50 px at 300 DPI).
    horizontal = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(80, w // 25), 1)))
    vertical = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(70, h // 30))))
    return horizontal, vertical


def detect_tables(gray: np.ndarray, min_rows: int = 2, min_cols: int = 2) -> list[TableRegion]:
    """Find ruled tables with at least ``min_rows`` x ``min_cols`` cells."""
    horizontal, vertical = rule_masks(gray)
    grid = cv2.dilate(cv2.bitwise_or(horizontal, vertical), np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    page_w = gray.shape[1]
    tables: list[TableRegion] = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w < page_w * 0.15 or h < 40:
            continue
        h_sub = horizontal[y:y + h, x:x + w] > 0
        v_sub = vertical[y:y + h, x:x + w] > 0
        rows = _line_positions(h_sub.sum(axis=1), w * 0.5)
        cols = _line_positions(v_sub.sum(axis=0), h * 0.5)
        if len(rows) < min_rows + 1 or len(cols) < min_cols + 1:
            continue
        tables.append(TableRegion(
            left=x, top=y, width=w, height=h,
            row_edges=tuple(y + r for r in rows), col_edges=tuple(x + c for c in cols),
        ))
    return sorted(tables, key=lambda t: (t.top, t.left))


RULE_BAND = 7  # px either side of a detected rule centre that may be erased


def erase_rules(image: np.ndarray, gray: np.ndarray, tables: list[TableRegion]) -> np.ndarray:
    """Copy of ``image`` with table rules painted white, so OCR does not read them as text.

    Only rule pixels within a narrow band around each detected row/column rule are erased,
    which leaves letter strokes inside the cells intact.
    """
    if not tables:
        return image
    horizontal, vertical = rule_masks(gray)
    band = np.zeros_like(horizontal)
    for t in tables:
        x0, x1 = max(0, t.left - RULE_BAND), t.left + t.width + RULE_BAND
        y0, y1 = max(0, t.top - RULE_BAND), t.top + t.height + RULE_BAND
        for y in t.row_edges:
            band[max(0, y - RULE_BAND):y + RULE_BAND + 1, x0:x1] |= horizontal[
                max(0, y - RULE_BAND):y + RULE_BAND + 1, x0:x1]
        for x in t.col_edges:
            band[y0:y1, max(0, x - RULE_BAND):x + RULE_BAND + 1] |= vertical[
                y0:y1, max(0, x - RULE_BAND):x + RULE_BAND + 1]
    band = cv2.dilate(band, np.ones((3, 3), np.uint8))
    out = image.copy()
    out[band > 0] = 255
    return out
