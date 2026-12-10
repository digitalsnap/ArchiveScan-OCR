"""Forms: fill-in lines and white headings on dark bars, prepared so OCR reads the words.

Both change only the image given to the OCR engine; the page the reviewer sees is untouched.

- **Fill-in lines.** Rows of dots or dashes (``NAME ..........``) and thin underlines are
  read as letters ("aaaasaaa", "sesese"). They are found as chains of at least six small
  marks, or one long thin line, at least 0.3 inch long, and painted white. A lone period,
  hyphen or the dot of an ``i`` is never part of such a chain.
- **Dark bars.** Section headings printed in white on a black or dark bar (``EDUCATION``)
  are read as noise after black-and-white conversion. A bar is a wide, solid dark shape,
  0.08 to 1.2 inch tall, with light letters inside it. Inside the bar the letters are made
  black and the bar white, so the heading reads like ordinary text.
- **Rows.** With its fill-in lines gone, the OCR engine sees a form as columns of labels
  and reads all of the left labels before the right ones. On a page with at least
  ``FORM_LINES`` fill-in lines, words are put back into rows, top to bottom and left to
  right, one row per paragraph, as the form is filled in. The fill-in lines found are kept
  (as boxes), so the layout can put them back as dotted tab leaders.
- **Leftovers.** Unsure bits a form page leaves behind (dot fragments, photo-box corners)
  are dropped; see :func:`drop_form_junk`. A "fill-in line" inside a dark bar is the
  bar's own edge and is not one (see :func:`off_bars`). Bold capitals on a bar are often
  read in pieces ("EM PLOYM E NT"); see :func:`join_bar_pieces`.
- **Drawing.** The bars' outlines are kept so they can be drawn as printed; rules, boxes
  and frame lines are traced in :mod:`app.engine.drawing`.
- **Second look.** The OCR engine's page analysis sometimes passes over a short line of
  small print beside a bar or a box (``(NOT RELATED TO YOU)``) although it reads it well
  on its own. :func:`unread_text` finds letter-sized ink no word covers, to be read again.

Lengths are in inches and converted with the page's resolution.
"""

from __future__ import annotations

import dataclasses
import statistics
from collections.abc import Sequence

import cv2
import numpy as np

from app.engine.drawing import Drawn, trace
from app.engine.ocr.base import OcrWord
from app.engine.preprocess import adaptive_threshold

DOT_WIDE = 0.1      # a dot or dash of a fill-in line is at most this wide...
DOT_TALL = 0.04     # ...and this tall (a blurred photo's dots are about 0.03)
RULE_THICK = 0.02   # a thin underline is at most this thick
DOT_GAP = 0.05      # dots this far apart still belong to one line
MIN_LINE = 0.3      # shortest fill-in line
MIN_DOTS = 6        # marks in a row before they count as a line
EVEN_DOTS = 0.25    # a dotted line's gaps vary at most this much (std / mean); the specks
                    # of a pattern behind an ID's text, or a row of tiny letters, do not
FORM_LINES = 5      # a page with at least this many fill-in lines is a form
ROW_OVERLAP = 0.5   # words sharing this much of the smaller height sit on one row

BAR_MIN_TALL = 0.08
BAR_MAX_TALL = 1.2
BAR_MIN_WIDE = 0.5
BAR_ASPECT = 1.5    # a bar is at least this many times as wide as it is tall
BAR_SOLID = 0.18    # a bar holds a solid dark patch at least this share of its height across
MIN_LETTERS = 0.05  # share of the bar that is light (its letters; a bill's banner: about 6%)
LETTER_SMOOTH = 3   # pixels: the letters are told from the bar less smoothed, so dots stay
MAX_LETTERS = 0.6
STROKE = 0.025      # dark strokes thinner than this (text, ruled lines) are not bars
DARK = 0.5          # darker than this share of the nearby paper counts as dark
LIGHT_SPREAD = 1.2  # inches over which the paper's brightness is measured
JUNK_CONF = 60.0    # on a form, unsure bits below this confidence may be leftovers (see below)
JUNK_NONE = 10.0    # ... below this nothing was really read (it may still be a real word)
JUNK_BIT = 3        # ... a bit of at most this many letters or digits read with less
JUNK_FAINT = 25.0   #     confidence than this is dots or dirt
JUNK_TALL = 1.4     # ... one letter this many text heights tall is the edge of a photo box
JUNK_SPECK = 0.45   # ... anything less than this many text heights tall is a speck
JUNK_FRAME = 3.0    # a bit of 1-3 characters this many text heights tall is a frame edge, however
#                     sure the engine is
MARKS = set("-/&:#%") | {chr(0x2013), chr(0x2014), chr(0x20B1)}  # dashes, peso sign...
BAR_JOIN = 0.25     # letter heights: pieces of a bar heading closer than this are one word
EDGE_LINE = 0.15    # inches: "lines" this close to the top or bottom edge are specks, not lines
MISSED_CONF = 60.0  # a word found on a second look is kept only when read this surely
LETTER = (0.4, 2.0)  # text heights: ink this tall, and at most LETTER_WIDE wide, may be text
LETTER_WIDE = 3.0
SPACE = 0.8         # text heights: letters this close are one piece of text
MISSED_MAX = 40     # pieces of text looked at again on one page, at most

Box = tuple[int, int, int, int]  # x, y, width, height in image pixels


def _is_binary(image: np.ndarray) -> bool:
    return image.dtype == np.uint8 and bool(np.isin(image[::7, ::7], (0, 255)).all())


def _px(inches: float, dpi: int, least: int = 1) -> int:
    return max(least, round(inches * dpi))


def fill_line_mask(ink: np.ndarray, dpi: int) -> tuple[np.ndarray, list[Box]]:
    """True on the ink of dotted, dashed and thin fill-in lines (``ink``: 255 = ink).

    Also returns the box of each fill-in line, top to bottom. The dots of a printed line are
    evenly spaced; a run of unevenly spaced specks is not a line.
    """
    count, labels, stats, centres = cv2.connectedComponentsWithStats(ink, connectivity=8)
    if count <= 1:
        return np.zeros(ink.shape, bool), []
    widths, heights, areas = stats[:, 2], stats[:, 3], stats[:, 4]
    min_line = _px(MIN_LINE, dpi, 30)
    dot = (widths <= _px(DOT_WIDE, dpi, 3)) & (heights <= _px(DOT_TALL, dpi, 3))
    rule = (widths >= min_line) & (areas / np.maximum(widths, 1) <= _px(RULE_THICK, dpi, 2))
    dot[0] = rule[0] = False
    marks = dot | rule
    mark_px = marks[labels]
    gap = _px(DOT_GAP, dpi, 4) | 1  # odd: an even-sized closing shifts the marks a pixel
    joined = cv2.morphologyEx(mark_px.astype(np.uint8) * 255, cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_RECT, (gap, 1)))
    chains, chain_of, chain_stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    owner = np.zeros(count, np.int32)  # the chain each mark lies in
    owner[labels[mark_px]] = chain_of[mark_px]
    dots = np.bincount(owner[dot], minlength=chains)
    rules = np.bincount(owner[rule], minlength=chains)
    keep = (chain_stats[:, 2] >= min_line) & ((dots >= MIN_DOTS) | (rules >= 1))
    keep[0] = False
    keep &= ~_uneven(owner, dot, centres[:, 0], keep & (rules == 0), chains)
    boxes = [(int(x), int(y), int(w), int(h)) for x, y, w, h, _ in chain_stats[keep]]
    # every mark of a line goes whole, and nothing else (a letter in a gap stays)
    return (keep[owner] & marks)[labels], sorted(boxes, key=lambda b: (b[1], b[0]))


def _uneven(owner: np.ndarray, dot: np.ndarray, x: np.ndarray, chosen: np.ndarray,
            chains: int) -> np.ndarray:
    """For each chosen chain of dots: True if the gaps between its dots vary too much."""
    ids = np.nonzero(dot & chosen[owner])[0]
    if len(ids) < 3:
        return np.zeros(chains, bool)
    chain = owner[ids]
    order = np.lexsort((x[ids], chain))
    chain, xs = chain[order], x[ids][order]
    same = chain[1:] == chain[:-1]
    gaps, of = np.diff(xs)[same], chain[1:][same]
    n = np.bincount(of, minlength=chains)
    mean = np.bincount(of, gaps, chains) / np.maximum(n, 1)
    spread = np.sqrt(np.maximum(np.bincount(of, gaps * gaps, chains) / np.maximum(n, 1)
                                - mean * mean, 0.0))
    return (n >= 2) & (spread > EVEN_DOTS * np.maximum(mean, 1e-6))


def erase_fill_lines(image: np.ndarray, dpi: int) -> tuple[np.ndarray, list[Box]]:
    """Copy of the OCR image with dotted, dashed and thin fill-in lines painted white.

    Also returns the box of each fill-in line erased, so the document can draw them again
    as dotted lines; specks along the top or bottom edge are erased but not returned.
    """
    binary = image if _is_binary(image) else adaptive_threshold(image)
    lines, found = fill_line_mask(np.where(binary < 128, 255, 0).astype(np.uint8), dpi)
    if not found:
        return image, []
    if binary is not image:  # grey page: also take the soft edge around each dot
        lines = cv2.dilate(lines.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    out = image.copy()
    out[lines] = 255
    edge, height = _px(EDGE_LINE, dpi), image.shape[0]
    return out, [b for b in found if edge <= b[1] + b[3] / 2 <= height - edge]


def _paper_light(gray: np.ndarray, dpi: int) -> np.ndarray:
    """How bright the paper is around each pixel (uneven light allowed)."""
    h, w = gray.shape
    step = 8
    small = cv2.resize(gray, (max(1, w // step), max(1, h // step)), interpolation=cv2.INTER_AREA)
    k = max(3, round(LIGHT_SPREAD * dpi / step)) | 1
    paper = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    paper = cv2.blur(paper, (k, k))
    return cv2.resize(paper, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.float32)


def _relative_dark(gray: np.ndarray, dpi: int, paper: np.ndarray | None = None,
                   smooth: int = 5) -> np.ndarray:
    """255 where the page, smoothed over ``smooth`` pixels, is clearly darker than the paper
    around it (uneven light allowed)."""
    if paper is None:
        paper = _paper_light(gray, dpi)
    level = cv2.medianBlur(gray, smooth).astype(np.float32) / np.maximum(paper, 1.0)
    return np.where(level < DARK, 255, 0).astype(np.uint8)


def dark_bars(gray: np.ndarray, dpi: int) -> list[tuple[tuple[int, int, int, int], np.ndarray,
                                                       np.ndarray]]:
    """Dark heading bars: (box, bar mask, letter mask) with masks the size of the box."""
    paper = _paper_light(gray, dpi)
    dark = _relative_dark(gray, dpi, paper)
    fine: np.ndarray | None = None  # for the letters, made once a bar is found
    k = _px(STROKE, dpi, 3) | 1
    core = cv2.morphologyEx(dark, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
    bars = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (_px(BAR_MIN_TALL, dpi) <= h <= _px(BAR_MAX_TALL, dpi)
                and w >= max(_px(BAR_MIN_WIDE, dpi), BAR_ASPECT * h)):
            continue
        shape = (labels[y:y + h, x:x + w] == i).astype(np.uint8) * 255
        # a bar that runs off the photo is closed along the edge, so the letters next to the
        # edge count as inside it (else "EMPLOYMENT" loses its "EM")
        if x == 0:
            shape[dark[y:y + h, 0] > 0, 0] = 255
        if x + w == gray.shape[1]:
            shape[dark[y:y + h, -1] > 0, -1] = 255
        # solid: a thick dark patch somewhere, not just heavy strokes of a bold title
        thickness = cv2.distanceTransform(shape, cv2.DIST_L2, 3).max() * 2
        if thickness < BAR_SOLID * h:
            continue
        outline, _ = cv2.findContours(shape, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        bar = np.zeros_like(shape)
        cv2.drawContours(bar, outline, -1, 255, cv2.FILLED)
        inner = cv2.erode(bar, np.ones((k, k), np.uint8)) > 0
        if fine is None:
            fine = _relative_dark(gray, dpi, paper, LETTER_SMOOTH)
        letters = inner & (fine[y:y + h, x:x + w] == 0)
        share = float(letters.sum()) / max(1, int(inner.sum()))
        if not MIN_LETTERS <= share <= MAX_LETTERS or area < 0.4 * int((bar > 0).sum()):
            continue
        bars.append(((x, y, w, h), bar > 0, letters))
    return bars


def flip_dark_bars(image: np.ndarray, gray: np.ndarray,
                   dpi: int) -> tuple[np.ndarray, list[Box], list[Box], list[Drawn]]:
    """Copy of the OCR image with headings on dark bars turned into black on white.

    Also returns the (x, y, width, height) of each bar turned, so it is read as text and
    not copied as a picture, of the white letters on it: the words printed on the bar
    (a bar's box can take in a line of ordinary text beside its rounded end), and the
    outline of each bar, to draw it as printed.
    """
    bars = dark_bars(gray, dpi)
    if not bars:
        return image, [], [], []
    out = image.copy()
    texts: list[Box] = []
    shapes: list[Drawn] = []
    for (x, y, w, h), bar, letters in bars:
        region = out[y:y + h, x:x + w]
        region[bar] = 255
        region[letters] = 0
        ys, xs = np.nonzero(letters)
        texts.append((x + int(xs.min()), y + int(ys.min()), int(xs.max() - xs.min()) + 1,
                      int(ys.max() - ys.min()) + 1))
        shapes += trace(bar, dpi, (x, y), "bar")
    return out, [box for box, _, _ in bars], texts, shapes


def off_bars(lines: Sequence[Box], bars: Sequence[Box]) -> list[Box]:
    """The fill-in lines that are not inside a dark bar (there they are the bar's edge)."""
    return [(x, y, w, h) for x, y, w, h in lines
            if not any(bx <= x + w / 2 <= bx + bw and by <= y + h / 2 <= by + bh
                       for bx, by, bw, bh in bars)]


def join_bar_pieces(words: Sequence[OcrWord], bars: Sequence[Box]) -> list[OcrWord]:
    """Pieces of one heading word on a dark bar joined again ("EM PLOYM E NT" -> "EMPLOYMENT").

    Bold capitals on a bar are read with gaps between letters about a sixth of the letter
    height; a space between words is about a third. Pieces closer than ``BAR_JOIN`` letter
    heights are one word; a lone "|" between them is the letter I. Marks such as a stray
    "." are not pieces of a word.
    """
    joined: dict[int, OcrWord] = {}  # first piece's index -> the word so far
    gone: set[int] = set()
    for bx, by, bw, bh in bars:
        inside = sorted((i for i, w in enumerate(words)
                         if bx <= w.center[0] <= bx + bw and by <= w.center[1] <= by + bh
                         and (w.text == "|" or any(ch.isalnum() for ch in w.text))),
                        key=lambda i: words[i].left)
        heads: list[int] = []
        for i in inside:
            word = words[i]
            same_row = [h for h in heads if _shares_row(word, joined[h].top, joined[h].bottom)]
            last = joined[same_row[-1]] if same_row else None
            if last is None or word.left - last.right >= BAR_JOIN * min(last.height,
                                                                         word.height):
                heads.append(i)
                joined[i] = word
                continue
            top, bottom = min(last.top, word.top), max(last.bottom, word.bottom)
            joined[same_row[-1]] = dataclasses.replace(
                last, text=last.text + ("I" if word.text == "|" else word.text),
                top=top, height=bottom - top, width=max(last.right, word.right) - last.left,
                conf=min(last.conf, word.conf))
            gone.add(i)
    return [joined.get(i, word) for i, word in enumerate(words) if i not in gone]


def drop_form_junk(words: Sequence[OcrWord], lines: Sequence[Box]) -> list[OcrWord]:
    """The words of a form page without the bits left over from its dots and frames.

    Marks with no letter or digit go, whatever their confidence, except those that mean
    something next to a word (``MARKS``: a dash, slash, peso sign...). Of the other words
    only unsure ones go (a printed label or a typed answer is read with confidence; a faint
    real label such as "ADDRESS" read at 20, or "(BEGIN" read at 0, stays):

    - ones sitting on a fill-in line (leftovers of its dots);
    - specks much shorter than the text;
    - short bits of one to three characters that are very unsure (dots, dirt), and single
      letters far taller than the text (the edge of a photo box or a shadow);
    - longer ones where nothing was really read that are also far taller than the text
      (letters run together with a frame).

    Bits of one to three characters taller than ``JUNK_FRAME`` text heights go even when
    read with confidence, and underscores at the ends of a word (a line's remains) are cut.
    A "|" just before a lowercase word is the word "I" ("| hereby certify").
    """
    if not words:
        return []
    unit = statistics.median(w.height for w in words)
    text = [w for w in words if any(ch.isalnum() for ch in w.text)]
    kept = []
    for word in words:
        if word.text == "|" and _before_lowercase(word, text, unit):
            word = dataclasses.replace(word, text="I")
        core = [ch for ch in word.text if ch.isalnum()]
        if not core:
            if set(word.text) <= MARKS and _beside_text(word, text, unit):
                kept.append(word)
            continue
        if len(core) <= JUNK_BIT and word.height >= JUNK_FRAME * unit:
            continue
        if word.text.strip("_") != word.text:
            word = dataclasses.replace(word, text=word.text.strip("_"))
        if word.conf < JUNK_CONF:
            cx, cy = word.center
            # leftover dots start on their line; a label whose line starts under it does not
            on_line = any(x - word.height / 2 <= word.left and cx <= x + w
                          and y - word.height <= cy <= y + h + word.height / 2
                          for x, y, w, h in lines)
            tall = word.height >= JUNK_TALL * unit
            faint = len(core) <= JUNK_BIT and word.conf < JUNK_FAINT
            bit = faint or (len(core) == 1 and tall)
            garbled = word.conf < JUNK_NONE and tall
            if on_line or bit or garbled or word.height < JUNK_SPECK * unit:
                continue
        kept.append(word)
    return kept


def _beside_text(mark: OcrWord, text: Sequence[OcrWord], unit: float) -> bool:
    """True if a word sits on the mark's row within two text heights of it."""
    return any(_shares_row(mark, w.top, w.bottom)
               and min(abs(w.left - mark.right), abs(mark.left - w.right)) <= 2 * unit
               for w in text)


def _before_lowercase(mark: OcrWord, text: Sequence[OcrWord], unit: float) -> bool:
    """True if a word starting with a small letter follows the mark a space or less away."""
    return any(_shares_row(mark, w.top, w.bottom) and 0 <= w.left - mark.right <= unit / 2
               and w.text[:1].islower() for w in text)


def unread_text(image: np.ndarray, words: Sequence[OcrWord], dpi: int) -> list[Box]:
    """Pieces of print the OCR engine passed over: letter-sized ink that no word read with
    confidence covers, grouped into lines. Boxes (with a margin) largest first."""
    sure = [w for w in words if w.conf >= JUNK_CONF and any(ch.isalnum() for ch in w.text)]
    unit = float(statistics.median(w.height for w in sure)) if sure else _px(0.1, dpi)
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    ink = (gray < 128).astype(np.uint8)
    pad = round(0.3 * unit)
    for w in sure:
        ink[max(0, w.top - pad):w.bottom + pad, max(0, w.left - pad):w.right + pad] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    if count <= 1:
        return []
    heights, widths = stats[:, 3], stats[:, 2]
    letters = (heights >= LETTER[0] * unit) & (heights <= LETTER[1] * unit) \
        & (widths <= LETTER_WIDE * unit)
    letters[0] = False
    joined = cv2.dilate(letters[labels].astype(np.uint8),
                        np.ones((1, max(1, round(SPACE * unit))), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    pieces = sorted((tuple(int(v) for v in stats[i][:4]) for i in range(1, count)),
                    key=lambda b: b[2] * b[3], reverse=True)[:MISSED_MAX]
    margin = round(0.4 * unit)
    height, width = gray.shape
    boxes = []
    for x, y, w, h in pieces:
        x0, y0 = max(0, x - margin), max(0, y - margin)
        x1, y1 = min(width, x + w + margin), min(height, y + h + margin)
        boxes.append((x0, y0, x1 - x0, y1 - y0))
    return boxes


def _shares_row(word: OcrWord, top: float, bottom: float) -> bool:
    overlap = min(bottom, word.bottom) - max(top, word.top)
    return overlap >= ROW_OVERLAP * min(bottom - top, word.height)


def form_rows(words: Sequence[OcrWord]) -> list[OcrWord]:
    """The words renumbered so each row of the form is one line and one paragraph.

    Rows are found from where the words sit (top to bottom, then left to right), not from
    the OCR engine's columns. The words keep their places in the list, so indices into it
    stay valid.
    """
    if not words:
        return []
    typical = statistics.median(w.height for w in words)
    order = sorted(range(len(words)), key=lambda i: words[i].center[1])
    rows: list[list[int]] = []
    top = bottom = 0.0
    for i in order:
        word = words[i]
        if rows and _shares_row(word, top, bottom):
            rows[-1].append(i)
            if word.height <= 1.5 * typical:  # a tall word does not stretch the row
                top, bottom = min(top, word.top), max(bottom, word.bottom)
        else:
            rows.append([i])
            top, bottom = word.top, word.bottom
    renumbered = list(words)
    for row_no, row in enumerate(rows, start=1):
        for word_no, i in enumerate(sorted(row, key=lambda j: words[j].left), start=1):
            renumbered[i] = dataclasses.replace(words[i], block=1, par=row_no, line=1,
                                                word=word_no)
    return renumbered
