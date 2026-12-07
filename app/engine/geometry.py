"""Paper size, margins and spacing measured on the scan, so the Word page sits like the paper.

Everything comes from the page layout (OCR line and block boxes on the cleaned page):

- Paper: the scan's size, without the extra canvas added by straightening, snapped to A4,
  Letter, Folio ("long", 8.5 x 13 in) or Legal when close. A partial page (a photo of the top
  half) takes the smallest standard paper of the same width that holds it.
- Margins: from the paper edge to the outermost readable text, table or picture. The bottom
  margin is the space under the last block, but never more than the top margin: a half-empty
  page says nothing about where its bottom margin was. Nearly equal left and right margins
  are evened out so centred text stays centred.
- Spacing, per block: the gap above it beyond the normal gap between lines, the distance
  from line to line, left and first-line indents, centred, right-aligned or justified
  text, and the column widths of ruled tables.
- Form rows: the font size of the labels (from the height of their OCR boxes), where each
  label and the end of each fill-in line sit (tab stops, from the left margin), and the gap
  above the row less the space Word itself puts above the letters.

Lengths in :class:`PageSetup` are inches; lengths in :class:`BlockSpacing` are points.
"""

from __future__ import annotations

import itertools
import math
import statistics
from dataclasses import asdict, dataclass, field
from typing import Any

from app.engine.drawing import INK
from app.engine.layout import (
    FigureBlock,
    FormRow,
    LayoutBlock,
    PageLayout,
    Paragraph,
    TableBlock,
    column_blocks,
)

PAPERS = ((8.27, 11.69), (8.5, 11.0), (8.5, 13.0), (8.5, 14.0))  # A4, Letter, Folio, Legal
SIZE_TOLERANCE = 0.05  # share of a side within which a scan counts as standard paper
MIN_MARGIN = 0.3       # inches; printers cannot print closer to the edge
MIN_TEXT_WIDTH = 2.5   # inches that must stay between the margins
EVEN_MARGINS = 0.2     # inches; left and right margins closer than this are made equal
INDENT_MIN = 0.12      # inches; smaller offsets are scanning wobble, not indents
JUSTIFY_LINES = 4      # a paragraph needs this many lines to tell justified from ragged
JUSTIFY_FLUSH = 0.35   # line heights within which line ends count as flush
FONT_SLACK = 1.2       # template text may run this much wider than the scan's
READABLE_CONF = 60.0
POINTS_PER_INCH = 72.0
LETTER_BOX = 0.8       # an OCR box around capitals is about this share of the font size
WORD_LINE = 1.2        # a line in Word is about this many times the font size
WORD_DESCENT = 0.25    # ... and its baseline about this share of the font size above its foot
FONT_SIZES = (6.0, 36.0)  # smallest and largest font size measured
TAB_ROOM = 2.0          # points: tab stops stay this far inside the right margin


@dataclass
class Shape:
    """A line, box or bar of a form, drawn as printed.

    Closed outlines in points: x from the left margin, y from the baseline of the form row
    the shape goes with (down is positive). The first outline is the outer edge; any others
    are holes in it (the inside of a box). Filled with ``fill`` (hex RGB).
    """

    paths: list[list[tuple[float, float]]] = field(default_factory=list)
    fill: str = INK

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Shape:
        """Rebuild from a dict made by ``dataclasses.asdict``."""
        return cls([[(float(x), float(y)) for x, y in path] for path in data.get("paths", [])],
                   str(data.get("fill", INK)))


@dataclass
class PageSetup:
    """Paper size and margins of one page, in inches."""

    width: float
    height: float
    top: float
    bottom: float
    left: float
    right: float

    def to_dict(self) -> dict[str, float]:
        """Plain dict for JSON storage."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PageSetup:
        """Rebuild from :meth:`to_dict` output."""
        return cls(**{k: float(data[k]) for k in cls.__dataclass_fields__})


@dataclass
class BlockSpacing:
    """How one block sits on the page, in points."""

    space_before: float = 0.0
    line_spacing: float | None = None
    indent: float = 0.0
    first_indent: float = 0.0
    alignment: str = ""  # "left", "center", "right", "justify"; "" when not measured
    column_widths: list[float] = field(default_factory=list)  # ruled tables
    tabs: list[tuple[float, bool]] = field(default_factory=list)  # form rows: (position, dotted)
    font_size: float | None = None  # form rows: the labels' size on the paper
    bar_size: float | None = None   # ... and the size of its words on a dark bar
    shapes: list[Shape] = field(default_factory=list)  # form rows: lines and bars to draw


def unskewed(width: float, height: float, skew_degrees: float) -> tuple[float, float]:
    """Size of the page before straightening grew its canvas."""
    angle = math.radians(abs(skew_degrees))
    c, s = math.cos(angle), math.sin(angle)
    det = c * c - s * s
    if angle == 0 or det < 0.5:
        return width, height
    return (width * c - height * s) / det, (height * c - width * s) / det


def paper_size(width: float, height: float) -> tuple[float, float]:
    """Standard paper (width, height) for a scan of that many inches, or the scan's own size."""
    def close(value: float, standard: float) -> bool:
        return abs(value - standard) <= SIZE_TOLERANCE * standard

    for w, h in PAPERS:
        for pw, ph in ((w, h), (h, w)):  # portrait or landscape
            if close(width, pw) and close(height, ph):
                return pw, ph
    partial = [(abs(width - w), h, w) for w, h in PAPERS
               if close(width, w) and height <= h * (1 + SIZE_TOLERANCE)]
    if partial:
        _, h, w = min(partial)  # nearest width, then the shortest paper that holds the page
        return w, h
    return round(width, 2), round(height, 2)


def _is_readable(paragraph: Paragraph) -> bool:
    return any(w.conf >= READABLE_CONF and any(c.isalnum() for c in w.text)
               for _, w in paragraph.words)


def content_boxes(layout: PageLayout) -> list[tuple[int, int, int, int]]:
    """Boxes that define the margins: readable text, tables and pictures."""
    return [b.bbox for b in layout.blocks if not isinstance(b, Paragraph) or _is_readable(b)]


def page_setup(layout: PageLayout) -> PageSetup | None:
    """Paper and margins of a page; None for a page with nothing readable on it."""
    boxes = content_boxes(layout)
    if not boxes:
        return None
    dpi = layout.dpi
    width, height = layout.width / dpi, layout.height / dpi
    paper_w, paper_h = paper_size(*unskewed(width, height, layout.skew))
    dx, dy = max(0.0, width - paper_w) / 2, max(0.0, height - paper_h) / 2
    left = min(b[0] for b in boxes) / dpi - dx
    right = paper_w - (max(b[2] for b in boxes) / dpi - dx)
    top = min(b[1] for b in boxes) / dpi - dy
    below = paper_h - (max(b[3] for b in boxes) / dpi - dy)
    left, right, top = (max(MIN_MARGIN, v) for v in (left, right, top))
    if abs(left - right) < EVEN_MARGINS:
        left = right = (left + right) / 2
    bottom = max(MIN_MARGIN, min(below, top))
    if paper_w - left - right < MIN_TEXT_WIDTH:
        return None
    return PageSetup(*(round(v, 2) for v in (paper_w, paper_h, top, bottom, left, right)))


def _paragraphs(block: LayoutBlock) -> list[Paragraph]:
    if isinstance(block, Paragraph):
        return [block]
    if isinstance(block, FigureBlock):
        return block.paragraphs
    return []


def _pitches(paragraph: Paragraph) -> list[float]:
    """Distances from one line's top to the next one's."""
    return [b.top - a.top for a, b in itertools.pairwise(paragraph.lines) if b.top > a.top]


def _line_gaps(paragraph: Paragraph) -> list[float]:
    """Blank space between consecutive lines."""
    return [b.top - a.bottom for a, b in itertools.pairwise(paragraph.lines)
            if b.top > a.top]


def block_spacing(layout: PageLayout) -> list[BlockSpacing]:
    """Spacing of each block of the page, in the order of ``layout.blocks``."""
    dpi = layout.dpi

    def points(px: float) -> float:
        return round(px / dpi * POINTS_PER_INCH * 2) / 2  # nearest half point

    paragraphs = [p for b in layout.blocks for p in _paragraphs(b)]
    pitches = [x for p in paragraphs for x in _pitches(p)]
    gaps = [x for p in paragraphs for x in _line_gaps(p)]
    page_pitch = statistics.median(pitches) if pitches else None
    if gaps:
        line_gap = max(0.0, statistics.median(gaps))
    elif paragraphs:
        line_gap = 0.3 * statistics.median(p.height for p in paragraphs)
    else:
        line_gap = 0.0
    boxes = content_boxes(layout)
    area = (min(b[0] for b in boxes), max(b[2] for b in boxes)) if boxes else (0, layout.width)
    # a photo can show a form to the edge of the picture, wider than the paper's text width:
    # its rows are then squeezed in (tabs, indents, letters), keeping their columns in line
    fit = 1.0
    setup = page_setup(layout)
    if setup is not None:
        room = (setup.width - setup.left - setup.right) * POINTS_PER_INCH
        wide = (area[1] - area[0]) / dpi * POINTS_PER_INCH
        if TAB_ROOM < room < wide:
            fit = (room - TAB_ROOM) / wide

    columns = column_blocks(layout.blocks)
    out: list[BlockSpacing] = []
    jumps: list[BlockSpacing] = []  # tops of new columns: nothing measured above them
    previous_bottom: int | None = None  # lowest edge so far
    previous: object = None
    owed = 0.0  # points the last row was set lower than on the paper (no negative space)
    for block in layout.blocks:
        spacing = BlockSpacing()
        top, bottom = block.bbox[1], block.bbox[3]
        row = block if isinstance(block, FormRow) else None
        if row is not None:
            _place_row(row, spacing, area, points, fit)
        if previous_bottom is not None:
            if row is not None and isinstance(previous, FormRow):
                # one form row after another: baseline to baseline, less Word's line and the
                # change in how far below its baseline each line reaches (their boxes grow
                # when a photo is a little tilted, so box edges are not used). A row printed
                # closer than Word can set it is made up for by the rows after it.
                size = max(spacing.font_size or 0.0, spacing.bar_size or 0.0)
                before = max(out[-1].font_size or 0.0, out[-1].bar_size or 0.0)
                foot = WORD_DESCENT * (before - size)
                pitch = (row.baseline - previous.baseline) / dpi * POINTS_PER_INCH
                want = pitch - WORD_LINE * size - foot - owed
                spacing.space_before = max(0.0, round(want * 2) / 2)
                owed = spacing.space_before - want  # rounding included, so nothing adds up
            elif top < previous_bottom:
                jumps.append(spacing)
            elif row is not None:  # Word puts its own space above the letters: take it off
                # (a blank row's box is its line, at the foot of Word's line: no letters above)
                size = max(spacing.font_size or 0.0, spacing.bar_size or 0.0)
                above = max(row.text_height, row.bar_height) if row.words else 0.0
                lead = WORD_LINE * size - points(above)
                spacing.space_before = max(0.0, round(
                    (points(top - previous_bottom) - lead) * 2) / 2)
            else:
                spacing.space_before = points(max(0.0, top - previous_bottom - line_gap))
        previous_bottom = bottom if previous_bottom is None else max(previous_bottom, bottom)
        previous = block
        own = _paragraphs(block)
        if own:
            pitch = [x for p in own for x in _pitches(p)]
            # line tops move with capitals and ascenders: one or two pitches are too noisy
            value = statistics.median(pitch) if len(pitch) >= 2 else page_pitch
            spacing.line_spacing = points(value) if value else None
        if isinstance(block, TableBlock):
            edges = block.region.col_edges
            spacing.column_widths = [points(b - a) for a, b in itertools.pairwise(edges)]
        if isinstance(block, Paragraph):
            if any(block is c for c in columns):  # Word gets one column: no indent or alignment
                spacing.alignment = "left"
            else:
                _place(block, spacing, area, dpi, points)
        out.append(spacing)
    # in Word a new column follows the previous one: give it the usual gap between
    # paragraphs in the columns (or on the page, when the columns show none)
    measured = [(block, s) for block, s in zip(layout.blocks, out, strict=True)
                if s.space_before > 0 and not any(s is j for j in jumps)]
    gaps = [s.space_before for block, s in measured if any(block is c for c in columns)] \
        or [s.space_before for _, s in measured]
    usual = round(statistics.median(gaps) * 2) / 2 if gaps else 0.0
    for spacing in jumps:
        spacing.space_before = usual
    _place_drawn(layout, out, area, fit)
    return out


def _place_drawn(layout: PageLayout, out: list[BlockSpacing], area: tuple[int, int],
                 fit: float) -> None:
    """Each line, box or bar of a form goes with the row whose baseline is nearest its middle,
    so it moves with that row; it is measured from the left margin and the row's baseline,
    across scaled by ``fit`` like the row's tab stops."""
    rows = [(n, block) for n, block in enumerate(layout.blocks) if isinstance(block, FormRow)]
    if not rows:
        return
    scale = POINTS_PER_INCH / layout.dpi
    for drawn in layout.drawn:
        _, top, _, height = drawn.box
        n, row = min(rows, key=lambda r: abs(r[1].baseline - (top + height / 2)))
        base = row.baseline
        out[n].shapes.append(Shape([[(round((x - area[0]) * scale * fit, 1),
                                      round((y - base) * scale, 1)) for x, y in path]
                                    for path in drawn.paths]))


def _place_row(row: FormRow, spacing: BlockSpacing, area: tuple[int, int], points,
               fit: float = 1.0) -> None:
    """Font size, indent and tab stops of a form row, measured from the left margin and
    scaled by ``fit`` (below 1 when the row is wider than the paper's text width).

    A blank answer row gets the labels' size too, so its line is as tall as theirs.
    """
    def size(height: float) -> float:
        measured = round(points(height) * fit / LETTER_BOX * 2) / 2
        return min(max(measured, FONT_SIZES[0]), FONT_SIZES[1])

    def across(px: float) -> float:
        return round(points(px) * fit * 2) / 2

    spacing.font_size = size(row.text_height)
    if row.bar_height:
        spacing.bar_size = size(row.bar_height)
    spacing.alignment = "left"
    indent = across(row.box[0] - area[0])
    if indent >= INDENT_MIN * POINTS_PER_INCH:
        spacing.indent = indent
    spacing.tabs = [(across(stop.x - area[0]), stop.leader) for stop in row.stops]


def _place(paragraph: Paragraph, spacing: BlockSpacing, area: tuple[int, int], dpi: int,
           points) -> None:
    """Alignment and indents of a paragraph within the text area (left, right)."""
    lines = paragraph.lines
    unit = paragraph.height
    left_edge, right_edge = area
    tolerance = max(1.5 * unit, 0.02 * (right_edge - left_edge))
    lefts = [line.left for line in lines]
    rights = [line.right for line in lines]
    away_from_left = min(lefts) - left_edge > 2 * unit
    middle = (left_edge + right_edge) / 2
    if away_from_left and all(abs((a + b) / 2 - middle) <= tolerance
                              for a, b in zip(lefts, rights, strict=True)):
        spacing.alignment = "center"
        return
    if away_from_left and all(abs(r - right_edge) <= tolerance for r in rights) \
            and (len(lines) == 1 or max(lefts) - min(lefts) > unit):
        spacing.alignment = "right"
        return
    wrapped = len(lines) >= 2 and not paragraph.keep_lines
    flush = JUSTIFY_FLUSH * unit
    justified = wrapped and len(lines) >= JUSTIFY_LINES and \
        all(abs(r - max(rights)) <= flush for r in rights[:-1])
    spacing.alignment = "justify" if justified else "left"
    if wrapped:
        base = statistics.median(lefts[1:])
        first = lefts[0] - base
        indent = base - left_edge
    else:
        base, first = min(lefts), 0.0
        # lines kept as they are (signature blocks) must still fit in the template's font
        room = (right_edge - left_edge) - FONT_SLACK * (max(rights) - base)
        indent = min(base - left_edge, room)
    if indent >= INDENT_MIN * dpi:
        spacing.indent = points(indent)
    if abs(first) >= INDENT_MIN * dpi:
        spacing.first_indent = points(first)
