"""Rebuild reading structure from OCR words: words -> lines -> paragraphs, headings, tables,
plus the pictures (logos, banners) found on the page."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from app.engine.figures import Figure
from app.engine.ocr.base import OcrWord
from app.engine.tables import TableRegion

HEADING_RATIO = 1.25        # line height vs page median that marks a heading
HEADING1_RATIO = 1.6
HEADING_MAX_WORDS = 16
PARAGRAPH_GAP_RATIO = 1.15  # vertical gap (in line heights) that splits a paragraph
COLUMN_REACH = 2.5          # line heights: text this close above/below column text joins it


@dataclass
class Line:
    """Words on one text line, with their indices into the page's word list."""

    words: list[OcrWord]
    indices: list[int]

    @property
    def top(self) -> int:
        """Top edge."""
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> int:
        """Bottom edge."""
        return max(w.bottom for w in self.words)

    @property
    def left(self) -> int:
        """Left edge."""
        return min(w.left for w in self.words)

    @property
    def right(self) -> int:
        """Right edge."""
        return max(w.right for w in self.words)

    @property
    def width(self) -> int:
        """Width in pixels."""
        return self.right - self.left

    @property
    def height(self) -> float:
        """Typical glyph height: median word-box height (robust to ascenders/descenders)."""
        return float(statistics.median(w.height for w in self.words))

    @property
    def text(self) -> str:
        """Words joined with single spaces."""
        return " ".join(w.text for w in self.words)


@dataclass
class Paragraph:
    """A run of lines read as one paragraph, or a heading."""

    lines: list[Line]
    kind: str = "paragraph"  # "paragraph" | "heading"
    level: int = 0
    keep_lines: bool = False  # True for letterheads, addresses, signature blocks

    @property
    def words(self) -> list[tuple[int, OcrWord]]:
        """(page word index, word) pairs in reading order."""
        return [(i, w) for line in self.lines
                for i, w in zip(line.indices, line.words, strict=True)]

    @property
    def top(self) -> int:
        """Top edge."""
        return min(line.top for line in self.lines)

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        """(left, top, right, bottom)."""
        words = [w for line in self.lines for w in line.words]
        return (min(w.left for w in words), self.top, max(w.right for w in words),
                max(w.bottom for w in words))

    @property
    def height(self) -> float:
        """Median line height."""
        return float(statistics.median(line.height for line in self.lines))

    @property
    def text(self) -> str:
        """Lines joined with spaces (reflowed)."""
        return " ".join(line.text for line in self.lines)


@dataclass
class TableBlock:
    """A detected ruled table with the words that fall in each cell."""

    region: TableRegion
    cells: list[list[list[tuple[int, OcrWord]]]]

    @property
    def top(self) -> int:
        """Top edge."""
        return self.region.top

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        """(left, top, right, bottom)."""
        r = self.region
        return (r.left, r.top, r.left + r.width, r.top + r.height)

    def rows_text(self) -> list[list[str]]:
        """Cell texts row by row."""
        return [[" ".join(w.text for _, w in cell) for cell in row] for row in self.cells]


@dataclass
class FigureBlock:
    """Pictures in one band of the page, alone or beside text.

    With ``paragraphs`` it is a letterhead-style row (logo | centred lines | logo): pictures
    left of the text's centre go on the left, the others on the right.
    """

    figures: list[tuple[int, Figure]]  # (index among the page's figures, box), left to right
    paragraphs: list[Paragraph] = field(default_factory=list)

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        """(left, top, right, bottom) around the pictures and text."""
        boxes = [f.bbox for _, f in self.figures] + [p.bbox for p in self.paragraphs]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))

    @property
    def top(self) -> int:
        """Top edge."""
        return self.bbox[1]

    def text_center(self) -> float:
        """Horizontal centre of the text (of the whole band when there is none)."""
        boxes = [p.bbox for p in self.paragraphs] or [self.bbox]
        return (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2


LayoutBlock = Paragraph | TableBlock | FigureBlock


@dataclass
class PageLayout:
    """Reading-order blocks of one page."""

    page_index: int
    width: int
    height: int
    blocks: list[LayoutBlock] = field(default_factory=list)
    dpi: int = 300        # resolution of the page image
    skew: float = 0.0     # degrees the page was straightened by (its canvas grew)


def group_lines(words: list[OcrWord], indices: list[int]) -> list[Line]:
    """Group words by Tesseract's (block, paragraph, line) numbers, keeping reading order."""
    lines: dict[tuple[int, int, int], Line] = {}
    for idx, word in zip(indices, words, strict=True):
        key = (word.block, word.par, word.line)
        if key not in lines:
            lines[key] = Line([], [])
        lines[key].words.append(word)
        lines[key].indices.append(idx)
    for line in lines.values():
        order = sorted(range(len(line.words)), key=lambda i: line.words[i].left)
        line.words = [line.words[i] for i in order]
        line.indices = [line.indices[i] for i in order]
    return list(lines.values())


def group_paragraphs(lines: list[Line]) -> list[Paragraph]:
    """Group lines by Tesseract's (block, paragraph), splitting where the vertical gap is large."""
    if not lines:
        return []
    median_h = statistics.median(line.height for line in lines)
    paragraphs: list[Paragraph] = []
    current: list[Line] = []
    current_key: tuple[int, int] | None = None
    for line in lines:
        key = (line.words[0].block, line.words[0].par)
        gap = (line.top - current[-1].bottom) if current else 0
        if current and (key != current_key or gap > PARAGRAPH_GAP_RATIO * median_h):
            paragraphs.append(Paragraph(current))
            current = []
        current.append(line)
        current_key = key
    if current:
        paragraphs.append(Paragraph(current))
    return paragraphs


def mark_headings(paragraphs: list[Paragraph]) -> None:
    """Mark short paragraphs set noticeably larger than the body text as headings."""
    heights = [line.height for p in paragraphs for line in p.lines if len(line.words) >= 2]
    if not heights:
        heights = [line.height for p in paragraphs for line in p.lines]
    if not heights:
        return
    body = statistics.median(heights)
    for para in paragraphs:
        word_count = sum(len(line.words) for line in para.lines)
        if len(para.lines) > 2 or word_count > HEADING_MAX_WORDS or body <= 0:
            continue
        ratio = para.height / body
        if ratio >= HEADING_RATIO:
            para.kind = "heading"
            para.level = 1 if ratio >= HEADING1_RATIO else 2


SHORT_LINE_RATIO = 0.7  # lines shorter than this share of the text width are not wrapped prose


def mark_line_breaks(paragraphs: list[Paragraph], columns: list[LayoutBlock]) -> None:
    """Flag paragraphs whose line breaks are intentional (letterheads, signature blocks).

    Wrapped prose fills its column, so its breaks are dropped when text is reflowed. A
    block is kept line-by-line when its lines are centred on each other with ragged left
    edges, or (outside ``columns``, see :func:`column_blocks`) when every line is well
    short of the text width.
    """
    flowing = [p for p in paragraphs if p.kind == "paragraph"]
    all_lines = [line for p in flowing for line in p.lines]
    if not all_lines:
        return
    text_width = max(line.right for line in all_lines) - min(line.left for line in all_lines)
    for para in flowing:
        if len(para.lines) < 2:
            continue
        unit = statistics.median(line.height for line in para.lines)
        lefts = [line.left for line in para.lines]
        centres = [(line.left + line.right) / 2 for line in para.lines]
        centred = (max(lefts) - min(lefts) > 2 * unit
                   and max(centres) - min(centres) < 1.5 * unit)
        in_column = any(para is block for block in columns)
        reference = max(line.width for line in para.lines) if in_column else text_width
        short = all(line.width < SHORT_LINE_RATIO * reference for line in para.lines)
        para.keep_lines = centred or (short and not in_column)


def assign_table_words(
    words: list[OcrWord], tables: list[TableRegion]
) -> tuple[list[TableBlock], list[int]]:
    """Put words whose centre lies in a table into its cells; return tables and leftover indices."""
    blocks = [TableBlock(t, [[[] for _ in range(t.cols)] for _ in range(t.rows)]) for t in tables]
    leftover: list[int] = []
    for idx, word in enumerate(words):
        cx, cy = word.center
        for block in blocks:
            cell = block.region.cell_of(cx, cy) if block.region.contains(cx, cy) else None
            if cell is not None:
                block.cells[cell[0]][cell[1]].append((idx, word))
                break
        else:
            leftover.append(idx)
    for block in blocks:
        for row in block.cells:
            for c, cell in enumerate(row):
                row[c] = order_cell_words(cell)
    return blocks, leftover


def order_cell_words(items: list[tuple[int, OcrWord]]) -> list[tuple[int, OcrWord]]:
    """Reading order inside a table cell: cluster words into lines by vertical centre, then x."""
    if len(items) < 2:
        return items
    by_y = sorted(items, key=lambda item: item[1].center[1])
    lines: list[list[tuple[int, OcrWord]]] = [[by_y[0]]]
    for item in by_y[1:]:
        line = lines[-1]
        centre = statistics.mean(w.center[1] for _, w in line)
        tolerance = 0.5 * statistics.median(w.height for _, w in line)
        if abs(item[1].center[1] - centre) <= tolerance:
            line.append(item)
        else:
            lines.append([item])
    return [item for line in lines for item in sorted(line, key=lambda it: it[1].left)]


def build_page_layout(
    words: list[OcrWord], width: int, height: int, page_index: int = 0,
    tables: list[TableRegion] | None = None, figures: list[Figure] | None = None,
    dpi: int | None = None, skew: float = 0.0,
) -> PageLayout:
    """Build the reading-order layout of one page from its OCR words (and pictures)."""
    table_blocks, flow = assign_table_words(words, tables or [])
    lines = group_lines([words[i] for i in flow], flow)
    paragraphs = group_paragraphs(lines)
    mark_headings(paragraphs)
    blocks: list[LayoutBlock] = list(paragraphs)
    for table in table_blocks:
        if not any(cell for row in table.cells for cell in row):
            continue
        position = next((i for i, b in enumerate(blocks) if b.top > table.top), len(blocks))
        blocks.insert(position, table)
    multi_column = has_columns(blocks)  # pictures beside a letterhead are not columns
    mark_line_breaks(paragraphs, column_blocks(blocks))
    ordered = blocks if multi_column else sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0]))
    if figures:
        ordered = place_figures(ordered, figures)
    return PageLayout(page_index=page_index, width=width, height=height, blocks=ordered,
                      dpi=dpi or 300, skew=skew)


def place_figures(blocks: list[LayoutBlock], figures: list[Figure]) -> list[LayoutBlock]:
    """Insert pictures into the reading order.

    A picture beside text (sharing a horizontal band with it) forms a row with that text, so
    a letterhead stays logo | lines | logo. Pictures with no text beside them that share a
    band are kept together; each such group goes in by its top edge.
    """
    paragraphs = [b for b in blocks if isinstance(b, Paragraph)]
    groups: list[FigureBlock] = []
    for index, figure in enumerate(figures):
        group = FigureBlock([(index, figure)],
                            [p for p in paragraphs if _side_by_side(figure.bbox, p.bbox)])
        for other in list(groups):
            shares_text = any(p is q for p in group.paragraphs for q in other.paragraphs)
            same_band = not group.paragraphs and not other.paragraphs \
                and _side_by_side(figure.bbox, other.bbox)
            if shares_text or same_band:
                group.figures += other.figures
                group.paragraphs += [q for q in other.paragraphs
                                     if not any(q is p for p in group.paragraphs)]
                groups.remove(other)
        groups.append(group)
    for group in groups:
        group.figures.sort(key=lambda item: item[1].left)
        group.paragraphs.sort(key=lambda p: p.top)

    out: list[LayoutBlock] = []
    for block in blocks:
        owner = next((g for g in groups if any(p is block for p in g.paragraphs)), None)
        if owner is None:
            out.append(block)
        elif not any(owner is b for b in out):
            out.append(owner)
    for group in sorted((g for g in groups if not g.paragraphs), key=lambda g: g.top):
        position = next((i for i, b in enumerate(out) if b.top > group.top), len(out))
        out.insert(position, group)
    return out


def _side_by_side(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    """True when two boxes share a horizontal band but do not overlap horizontally."""
    overlap = min(a[3], b[3]) - max(a[1], b[1])
    shorter = max(1, min(a[3] - a[1], b[3] - b[1]))
    return overlap > 0.5 * shorter and (a[2] < b[0] or b[2] < a[0])


def has_columns(blocks: list[LayoutBlock]) -> bool:
    """True when any two blocks sit side by side (a multi-column page)."""
    boxes = [b.bbox for b in blocks]
    return any(_side_by_side(boxes[i], boxes[j])
               for i in range(len(boxes)) for j in range(i + 1, len(boxes)))


def column_blocks(blocks: list[LayoutBlock]) -> list[LayoutBlock]:
    """Blocks set in columns.

    Blocks side by side with another block are in columns; so are blocks stacked closely
    above or below one of them in the same column. Text that spans the gap between the
    columns (a title over them) or stands well apart (a signature block under them) is not.
    """
    members = [b for b in blocks
               if any(o is not b and _side_by_side(b.bbox, o.bbox) for o in blocks)]
    if not members:
        return []
    gutters = [(a.bbox[2], b.bbox[0]) for a in members for b in members
               if a.bbox[2] < b.bbox[0] and _side_by_side(a.bbox, b.bbox)]
    heights = [b.height for b in blocks if isinstance(b, Paragraph)]
    reach = COLUMN_REACH * (statistics.median(heights) if heights else 40.0)

    def crosses_gutter(box: tuple[int, int, int, int]) -> bool:
        return any(box[0] < start and box[2] > end for start, end in gutters)

    def stacked(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
        overlap = min(a[2], b[2]) - max(a[0], b[0])
        gap = max(a[1] - b[3], b[1] - a[3])
        return overlap > 0 and gap <= reach

    grew = True
    while grew:
        grew = False
        for block in blocks:
            if any(block is m for m in members) or crosses_gutter(block.bbox):
                continue
            if any(stacked(block.bbox, m.bbox) for m in members):
                members.append(block)
                grew = True
    return members


def order_blocks(blocks: list[Paragraph | TableBlock]) -> list[Paragraph | TableBlock]:
    """Reading order for a page.

    Single-column pages (no two blocks side by side) are read top to bottom, which fixes
    Tesseract occasionally listing a block out of order. Pages with columns keep
    Tesseract's order, which already reads one column before the next.
    """
    if has_columns(blocks):
        return blocks
    return sorted(blocks, key=lambda b: (b.bbox[1], b.bbox[0]))
