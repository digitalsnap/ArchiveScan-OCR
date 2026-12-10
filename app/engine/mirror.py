"""The mirror copy of a page: the page picture with the text drawn back over it, editable.

Everything on the page that is not lifted text (logos, banners, photos, barcodes, boxes,
rules, shading, stamps, signatures) stays exactly as it is in the page picture. The words
are taken out of the picture and drawn over it as text, in the same place, in the standard
font that fits them best (see ``fontfit``), at the same size, weight and colour.

* Scans, photos and screenshots: each lifted word's letters are found by their colour
  against the paper around them (its commonest colour), rules and box edges crossing them
  are kept, and the letters are painted over: with the paper's colour where it is even,
  from their surroundings elsewhere (``cv2.inpaint``). Rows of boxes with one character
  each get one character per box, and their walls are kept. Small print on a small or
  blurred image needs care: the engine may read two printed rows as one line, or give a
  word a box reaching into the next row, and blurred letters run together into strokes as
  long as a rule; see ``_printed_rows``, ``_bands`` and ``_rules``. A line read in two
  sizes of letters is drawn as two (``_by_size``).
* PDF pages with their own text: the picture is the page rendered without its text
  (``pdftext.render_without_text``), and each word keeps the file's size, weight, colour
  and baseline.

Print is lifted only when its reading can be trusted: a word the reviewer left as read stays
in the picture when it was read unsurely (under ``JUNK_CONF``), or is a lone mark or signs
only read under ``SIGN_CONF``, or when its text, drawn in the page's font, does not look like
its print (``fontfit.likeness`` under ``MATCH``, or ``CLEAR_MATCH`` for a word of one or two
characters or large print: an icon or rating stars read as letters, a word given half of the
next word's letters, a misread word; tiny print shows too little of its shape and is only
checked for its width). Such readings would spoil the
copy drawn over the print; once the reviewer corrects the word, it is lifted. Words the
reviewer deleted stay in the picture too (see ``mirror_text``), as does turned text, and a
lone word left as read beside any of these. Erasing the words around them leaves their boxes
alone. The page's font family is the one whose letters look most like those of the words
read surely (``_checked``); with too few of them, the one whose letters are as wide.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from app.engine import fontfit, pdftext
from app.engine.combs import INK_SHARE, INK_TALL, Comb, find_combs
from app.engine.combs import PAD as COMB_PAD
from app.engine.document import EditableDocument
from app.engine.figures import CONFIDENT_WORD
from app.engine.geometry import PageSetup
from app.engine.mirror_text import PageText, Placed, reviewed_text
from app.engine.ocr.base import OcrWord

POINTS = 72.0
JUNK_CONF = CONFIDENT_WORD  # a word read less surely and left as read stays in the picture
SIGN_CONF = 85.0     # ... as does one of signs only (no letter or digit) read below this
MATCH = 0.6          # ... and one whose text, drawn in the page's font, looks less like its
                     # print than this (fontfit.likeness: 0.8 and up for words read right)
CLEAR_MATCH = 0.8    # ... or than this, for a word of up to SHORT letters or digits (an
SHORT = 2            # icon is easily read as one) or one LARGE times the page's usual word
LARGE = 2.0          # height or taller (large print shows its letters clearly)
TINY = 8             # pixels of the picture before it was enlarged: letters shorter than
                     # this show too little of their shape; read surely, they are lifted
                     # when as wide as their text is printed, within WIDTH_OFF times
WIDTH_OFF = 2.0
SURE_CONF = 85.0     # words read this surely, with SHAPE_CHARS letters or digits or more,
SHAPE_CHARS = 3      # choose the page's font by the shapes of their letters, when they have
SHAPE_LETTERS = 12   # this many between them (else by widths); the SHAPE_WORDS longest
SHAPE_WORDS = 60
TURNED = 2.5         # a word box this many times taller for its width than its text
                     # printed across is turned text: it stays in the picture
NEAR = 0.5           # text heights: a word on its own this close to print left in the
                     # picture (a photo, turned text) is taken as part of it
SPLIT = 1.5          # text heights: a wider gap between two words on a line splits it
SIZE_STEP = 1.5      # letters this many times bigger or smaller, two words on, split a line
ROW_HEIGHTS = 1.6    # lines this close in height, side by side, are one row
TALL = 1.3           # a word box this many times the height of its row's words also holds
                     # print from the rows next to it
RING = 0.01          # inches: the paper around a word, where its colour is measured
CORE = 0.45          # share of a word's contrast: its letters (colour, weight, ink box)
EDGE = 0.15          # share of the contrast: the letters' soft edges (erased with them)
FLAT_CONTRAST = 25   # colour distance: less contrast than this in a word box is no print
FLAT_PAPER = 12      # colour distance: paper this even is painted over with its colour
MIN_PAPER = 20       # pixels of paper clear of print needed to judge how even it is
PAPER_BIN = 32       # colour levels taken as one when finding the paper's commonest colour
INK_MIDDLE = 75      # percent of the letters' pixels paler than those their colour is from
RULE = 1.5           # text heights: straight strokes this long are rules, not letters
FIT_PAPER = 1.03     # a picture up to this much bigger than the paper still fits on it
TYPED_STEP = 1.3     # font sizes from a line to a paragraph typed under it
TYPED_MARGIN = 36.0  # points: where text typed on an empty page starts
DARK = "000000"
BOLD_WEIGHT = 600    # a PDF font this heavy is drawn bold


@dataclass
class MirrorRun:
    """A stretch of a line's text with one review state."""

    text: str
    weak: bool = False
    ai_from: str | None = None


@dataclass
class MirrorLine:
    """One text box: a line (or the part of one between wide gaps) and how to draw it."""

    runs: list[MirrorRun]
    fit: fontfit.Fit
    color: str = DARK

    @property
    def text(self) -> str:
        """The line's text."""
        return "".join(run.text for run in self.runs)


@dataclass
class MirrorPage:
    """One page of the mirror copy, in points from the paper's top left corner."""

    width: float
    height: float
    background: np.ndarray          # RGB: the page picture without the lifted text
    image_width: float              # the picture's size on the paper (placed at 0, 0)
    image_height: float
    lines: list[MirrorLine] = field(default_factory=list)


@dataclass
class _Ink:
    core: np.ndarray    # bool, a crop of the page: the letters
    edge: np.ndarray    # bool: the letters with their soft edges, widened (what is erased)
    origin: tuple[int, int]
    paper: np.ndarray   # RGB: the colour around them
    flat: bool          # the paper around them is one even colour

    def box(self) -> tuple[int, int, int, int] | None:
        ys, xs = np.nonzero(self.core)
        if not len(xs):
            return None
        x, y = self.origin
        return x + int(xs.min()), y + int(ys.min()), x + int(xs.max()) + 1, y + int(ys.max()) + 1


def _rgb(image: np.ndarray) -> np.ndarray:
    return np.stack([image] * 3, axis=2) if image.ndim == 2 else image[:, :, :3]


def _clip(box: tuple[int, int, int, int], shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    height, width = shape[:2]
    x0, y0, x1, y1 = box
    return max(0, x0), max(0, y0), min(width, x1), min(height, y1)


def _paper(image: np.ndarray, box: tuple[int, int, int, int], ring: int) -> np.ndarray:
    """The colour around a box: the commonest colour in a thin ring just outside it (not a
    box wall or the next words' letters passing through it), as its pixels' median."""
    x0, y0, x1, y1 = _clip((box[0] - ring, box[1] - ring, box[2] + ring, box[3] + ring),
                           image.shape)
    area = image[y0:y1, x0:x1].reshape(-1, 3)
    inner = np.zeros((y1 - y0, x1 - x0), bool)
    ix0, iy0 = max(0, box[0] - x0), max(0, box[1] - y0)
    inner[iy0:iy0 + (box[3] - box[1]), ix0:ix0 + (box[2] - box[0])] = True
    around = area[~inner.reshape(-1)]
    if not len(around):
        around = area
    bins = around.astype(np.int32) // PAPER_BIN
    keys = (bins[:, 0] * 256 + bins[:, 1]) * 256 + bins[:, 2]
    values, counts = np.unique(keys, return_counts=True)
    return np.median(around[keys == values[np.argmax(counts)]], axis=0)


def _ink(image: np.ndarray, box: tuple[int, int, int, int], ring: int, grow: int,
         keep: np.ndarray | None = None, paper: np.ndarray | None = None,
         within: tuple[int, int, int, int] | None = None) -> _Ink | None:
    """The letters inside ``box`` (x0, y0, x1, y1), told apart from the paper (by default the
    colour around the box) and from rules, box walls (``keep`` False) and other print. With
    ``within`` (a band of the box), only letters reaching into it."""
    x0, y0, x1, y1 = _clip((box[0] - ring, box[1] - ring, box[2] + ring, box[3] + ring),
                           image.shape)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    if paper is None:
        paper = _paper(image, box, ring)
    crop = image[y0:y1, x0:x1].astype(np.float32)
    distance = np.linalg.norm(crop - paper.astype(np.float32), axis=2)
    allowed = keep[y0:y1, x0:x1] if keep is not None else np.ones(distance.shape, bool)
    if not allowed.any():
        return None
    top = float(np.percentile(distance[allowed], 99))
    if top < FLAT_CONTRAST:
        return None
    core = distance >= CORE * top
    printed = distance >= max(12.0, EDGE * top)
    edge = printed.copy()
    lines = _rules(image, paper, box, (x0, y0, x1, y1), CORE * top, ring + grow)
    edge &= ~lines & allowed
    count, labels = cv2.connectedComponents(edge.astype(np.uint8), connectivity=8)
    inside = np.zeros_like(edge)
    bx0, by0, bx1, by1 = within or box
    inside[max(0, by0 - y0):by1 - y0, max(0, bx0 - x0):bx1 - x0] = True
    wanted = np.unique(labels[core & inside & edge])
    wanted = wanted[wanted > 0]
    if count <= 1 or not len(wanted):
        return None
    edge = np.isin(labels, wanted)
    core &= edge
    if grow > 0:
        edge = cv2.dilate(edge.astype(np.uint8), cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1))) > 0
    edge &= ~lines & allowed  # rules and walls next to the letters stay
    clear = ~(cv2.dilate(printed.astype(np.uint8), np.ones((2 * grow + 1,) * 2, np.uint8)) > 0)
    rest = distance[allowed & ~edge & clear]  # the paper itself, away from print of any kind
    if len(rest) < MIN_PAPER:
        rest = distance[allowed & ~edge & ~printed]
    flat = bool(len(rest)) and float(np.percentile(rest, 75)) < FLAT_PAPER
    return _Ink(core, edge, (x0, y0), paper, flat)


def _rules(image: np.ndarray, paper: np.ndarray, box: tuple[int, int, int, int],
           crop: tuple[int, int, int, int], threshold: float, reach: int) -> np.ndarray:
    """Rules and box walls within ``crop``, a pixel wider: straight strokes of full print
    (``threshold``) at least RULE text heights long that run on more than ``reach`` pixels
    past the word's ``box``. Blurred letters run together only in their soft edges, and
    end with the word."""
    length = max(3, round(RULE * (box[3] - box[1])))
    x0, y0, x1, y1 = crop
    wx0, wy0, wx1, wy1 = _clip((x0 - length, y0 - length, x1 + length, y1 + length),
                               image.shape)
    window = image[wy0:wy1, wx0:wx1].astype(np.float32)
    marks = (np.linalg.norm(window - paper.astype(np.float32), axis=2) >= threshold
              ).astype(np.uint8)
    found = np.zeros(marks.shape, bool)
    for across in (True, False):
        kernel = np.ones((1, length) if across else (length, 1), np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(
            cv2.morphologyEx(marks, cv2.MORPH_OPEN, kernel), connectivity=8)
        start, end = ((box[0] - wx0, box[2] - wx0) if across
                      else (box[1] - wy0, box[3] - wy0))
        axis = cv2.CC_STAT_LEFT if across else cv2.CC_STAT_TOP
        size = cv2.CC_STAT_WIDTH if across else cv2.CC_STAT_HEIGHT
        ids = [k for k in range(1, count) if stats[k, axis] < start - reach
               or stats[k, axis] + stats[k, size] > end + reach]
        if ids:
            found |= np.isin(labels, ids)
    if found.any():  # its edge too; a letter just under a rule keeps its own
        found = cv2.dilate(found.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    return found[y0 - wy0:y1 - wy0, x0 - wx0:x1 - wx0]


def _colour(image: np.ndarray, inks: Sequence[_Ink]) -> str:
    """The colour of the letters: the median of their most contrasting pixels (the middle
    of blurred strokes; their edges are paler)."""
    pixels = []
    for ink in inks:
        x, y = ink.origin
        h, w = ink.core.shape
        found = image[y:y + h, x:x + w][ink.core].astype(np.float32)
        if len(found):
            distance = np.linalg.norm(found - ink.paper.astype(np.float32), axis=1)
            pixels.append(found[distance >= np.percentile(distance, INK_MIDDLE)])
    if not pixels:
        return DARK
    colour = np.median(np.concatenate(pixels), axis=0)
    return "".join(f"{round(float(c)):02X}" for c in colour[:3])


def _erase(image: np.ndarray, inks: Sequence[_Ink], soften: float) -> np.ndarray:
    """The page picture with the letters taken out: on even paper painted with its colour,
    elsewhere (shading, gradients, pictures) filled in from around them."""
    out = image.copy()
    mask = np.zeros(image.shape[:2], np.uint8)
    for ink in inks:
        x, y = ink.origin
        h, w = ink.edge.shape
        if ink.flat:
            out[y:y + h, x:x + w][ink.edge] = np.round(ink.paper).astype(out.dtype)
        else:
            mask[y:y + h, x:x + w] |= ink.edge.astype(np.uint8)
    if mask.any():
        bgr = cv2.inpaint(cv2.cvtColor(out, cv2.COLOR_RGB2BGR), mask,
                          max(3, round(soften) + 2), cv2.INPAINT_TELEA)
        out = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    return out


def _lifted(words: Sequence[OcrWord], text: PageText | None, from_file: bool
            ) -> dict[int, Placed]:
    """The words drawn as text, with what to draw over each."""
    placed = dict(text.words) if text else {}
    out: dict[int, Placed] = {}
    for index, word in enumerate(words):
        item = placed.get(index)
        if item is None:
            if from_file:  # the file's own text: drawn as it is
                out[index] = Placed(word.text)
            continue
        if not item.text and not item.absorbed:
            continue
        if not from_file and _left_in_picture(word, item):
            continue
        out[index] = item
    return out


def _printed(image: np.ndarray, ink: _Ink) -> np.ndarray:
    """How much of the print each pixel of ``ink``'s letters holds (0 to 1, by how far its
    colour is from the paper's), over what is erased, cut to the letters."""
    x, y = ink.origin
    height, width = ink.core.shape
    crop = image[y:y + height, x:x + width].astype(np.float32)
    far = np.linalg.norm(crop - ink.paper.astype(np.float32), axis=2)
    full = float(np.percentile(far[ink.core], 90))
    amount = np.clip(far / max(1.0, full), 0.0, 1.0) * ink.edge
    ys, xs = np.nonzero(ink.core)
    return amount[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _fits(text: str, printed: np.ndarray) -> bool:
    """Whether the print is about as wide as ``text`` is at its height."""
    height, width = printed.shape[:2]
    shaped = fontfit.aspect(text)
    if not 0 < shaped < math.inf:
        return False
    return 1 / WIDTH_OFF <= width * shaped / height <= WIDTH_OFF


def _checked(image: np.ndarray, words: Sequence[OcrWord], lifted: Mapping[int, Placed],
             skip: set[int], ring: int, grow: int, soften: float, families: Sequence[str]
             ) -> tuple[dict[int, Placed], str | None]:
    """``lifted`` without the words not changed by a person whose text, drawn in the page's
    font, does not look like their print, and that font: the family whose letters look most
    like those of the words read surely (None when they are too few: chosen by widths).
    ``skip``: words read one character a box, checked by their boxes. ``soften``: pixels
    the print is blurred over (an enlarged picture: its enlargement)."""
    bands = _bands(words)
    blur = soften / 2
    masks: dict[int, np.ndarray] = {}
    for index in lifted:
        if index in skip or not lifted[index].text.strip():
            continue
        word = words[index]
        ink = _ink(image, (word.left, word.top, word.right, word.bottom), ring, grow,
                   within=bands.get(index))
        if ink is not None and ink.box() is not None:
            masks[index] = _printed(image, ink)

    def chars(index: int) -> int:
        return sum(1 for ch in lifted[index].text if ch.isalnum())

    def by_person(index: int) -> bool:
        item = lifted[index]
        return item.text != words[index].text and item.ai_from is None

    sure = sorted((i for i in masks if chars(i) >= SHAPE_CHARS
                   and (by_person(i) or words[i].conf >= SURE_CONF)),
                  key=lambda i: (-chars(i), i))[:SHAPE_WORDS]
    family = None
    if sum(chars(i) for i in sure) >= SHAPE_LETTERS:
        def score(name: str) -> float:
            return sum(chars(i) * (fontfit.likeness(lifted[i].text, masks[i], name, blur)
                                   or 0.0) for i in sure)
        scores = {name: score(name) for name in families}
        family = max(families, key=lambda name: scores[name])  # the first of equals
    heights = [w.height for w in words if any(ch.isalnum() for ch in w.text)]
    large = LARGE * float(np.median(heights)) if heights else float("inf")
    out = dict(lifted)
    for index, mask in masks.items():
        word = words[index]
        if by_person(index) or (word.conf >= SURE_CONF and mask.shape[0] < TINY * soften
                                and _fits(lifted[index].text, mask)):
            continue
        found = [fontfit.likeness(lifted[index].text, mask, name, blur)
                 for name in ([family] if family else families)]
        like = max((v for v in found if v is not None), default=None)
        clear = chars(index) <= SHORT or word.height >= large
        if like is not None and like < (CLEAR_MATCH if clear else MATCH):
            del out[index]
    return out, family


def _left_in_picture(word: OcrWord, item: Placed) -> bool:
    """Print better left as it is: turned text, and (left as read) a logo, barcode or photo
    read as letters."""
    if (len(word.text) >= 2 and word.height > word.width
            and word.height > TURNED * fontfit.aspect(word.text) * word.width):
        return True  # far taller than the text is printed across: written up or down
    if item.text != word.text:
        return False
    marks = [ch for ch in word.text if not ch.isspace()]
    return word.conf < JUNK_CONF or (word.conf < SIGN_CONF and (
        len(marks) == 1 or not any(ch.isalnum() for ch in marks)))


def _stray(indices: Sequence[int], words: Sequence[OcrWord], lifted: Mapping[int, Placed]
           ) -> bool:
    """A word on its own, left as read, beside print left in the picture: most likely part
    of the same photo or turned text, read better there than elsewhere."""
    if len(indices) != 1:
        return False
    word = words[indices[0]]
    if lifted[indices[0]].text != word.text:
        return False
    reach = NEAR * max(1, word.height)
    return any(other.left - reach < word.right and word.left < other.right + reach
               and other.top - reach < word.bottom and word.top < other.bottom + reach
               for n, other in enumerate(words) if n not in lifted)


def _printed_rows(members: Sequence[int], words: Sequence[OcrWord]) -> list[list[int]]:
    """One engine line as the rows it was printed on (small print can be read as one line
    running over two rows): each word, left to right, goes on the row whose last word it
    follows and overlaps most, by at least half the smaller height; failing that (its box
    over the last one's: a word read again), on the row it overlaps most."""
    pieces: list[list[int]] = []
    for index in sorted(members, key=lambda i: (words[i].left, i)):
        word = words[index]
        choices = []
        for piece in pieces:
            last = words[piece[-1]]
            low = max(1, min(word.height, last.height))
            overlap = (min(word.bottom, last.bottom) - max(word.top, last.top)) / low
            if overlap >= 0.5:
                choices.append((word.left - last.right >= -0.5 * low, overlap, piece))
        if choices:
            max(choices, key=lambda c: c[:2])[2].append(index)
        else:
            pieces.append([index])
    return pieces


def _bands(words: Sequence[OcrWord]) -> dict[int, tuple[int, int, int, int]]:
    """The words whose box is much taller than the other words on its row (blurred small
    print: the engine's box takes in some of the row above or below), each with the part of
    its box on its own row, where its letters must reach."""
    bands: dict[int, tuple[int, int, int, int]] = {}
    for row in _rows(words):
        if len(row) < 3:
            continue
        height = float(np.median([words[i].height for i in row]))
        top = round(float(np.median([words[i].top for i in row])))
        bottom = round(float(np.median([words[i].bottom for i in row])))
        for i in row:
            word = words[i]
            y0, y1 = max(word.top, top), min(word.bottom, bottom)
            if word.height > TALL * height and y1 - y0 >= 0.5 * height:
                bands[i] = (word.left, y0, word.right, y1)
    return bands


def _rows(words: Sequence[OcrWord]) -> list[list[int]]:
    """Word indices line by line, left to right: the engine's lines, cut where one runs on to
    the next printed row, and joined when lines it put in different blocks continue each
    other on the same row."""
    lines: dict[tuple[int, int, int], list[int]] = {}
    for index, word in enumerate(words):
        lines.setdefault((word.block, word.par, word.line), []).append(index)
    pieces = [piece for members in lines.values() for piece in _printed_rows(members, words)]
    rows: list[list[int]] = []
    for members in sorted(pieces, key=lambda m: min(words[i].left for i in m)):
        members.sort(key=lambda i: words[i].left)
        first = words[members[0]]
        for row in rows:
            last = words[row[-1]]
            low, high = sorted((max(1, first.height), max(1, last.height)))
            overlap = min(first.bottom, last.bottom) - max(first.top, last.top)
            gap = first.left - last.right
            if (-0.2 * low <= gap <= SPLIT * high and overlap >= 0.5 * low
                    and high <= ROW_HEIGHTS * low):
                row.extend(members)
                break
        else:
            rows.append(members)
    return rows


def _style(word: OcrWord) -> tuple[str, float, bool, str]:
    return word.font, word.size, word.weight >= BOLD_WEIGHT, word.color


def _segments(words: Sequence[OcrWord], lifted: Mapping[int, Placed]) -> list[list[int]]:
    """Lifted words row by row, split at wide gaps, at words left in the picture and (a PDF's
    own text) where the font, size, weight or colour changes: each piece is one text box."""
    segments: list[list[int]] = []
    for members in _rows(words):
        current: list[int] = []
        for index in members:
            word = words[index]
            if index not in lifted:
                if current:
                    segments.append(current)
                current = []
                continue
            if current:
                before = words[current[-1]]
                if (word.left - before.right > SPLIT * max(word.height, before.height, 1)
                        or _style(word) != _style(before)):
                    segments.append(current)
                    current = []
            current.append(index)
        if current:
            segments.append(current)
    return segments


def _apart(a: float, b: float) -> bool:
    return max(a, b) > SIZE_STEP * min(a, b)


def _by_size(indices: Sequence[int], found: Mapping[int, tuple[str, float, _Ink]], dpi: int,
             family: str) -> list[list[int]]:
    """A scanned line split where its letters change size ("Amount to Pay" in big letters,
    "(Total Amount Due)" small beside it): each piece is drawn at its own size. The next word
    must agree, so one word read or measured wrongly does not split a line."""
    sizes: dict[int, float] = {}
    for n in indices:
        if n not in found:
            continue
        part, _, ink = found[n]
        box = ink.box()
        if box is not None and any(ch.isalnum() for ch in part):
            guess = fontfit.estimate(part, _points(box, dpi), family)
            if guess is not None:
                sizes[n] = guess[0]
    measured = [n for n in indices if n in sizes]
    following = dict(itertools.pairwise(measured))
    pieces: list[list[int]] = [[]]
    for n in indices:
        here = [sizes[i] for i in pieces[-1] if i in sizes]
        after = following.get(n)
        if here and n in sizes and after is not None:
            middle = float(np.median(here))
            if (_apart(sizes[n], middle) and _apart(sizes[after], middle)
                    and (sizes[n] > middle) == (sizes[after] > middle)):
                pieces.append([])
        pieces[-1].append(n)
    return pieces


def _runs(indices: Sequence[int], lifted: Mapping[int, Placed]) -> list[MirrorRun]:
    runs: list[MirrorRun] = []
    for index in indices:
        item = lifted[index]
        if item.absorbed and not item.text:
            continue
        if runs and not item.glue:
            runs.append(MirrorRun(" "))
        runs.append(MirrorRun(item.text, item.weak, item.ai_from))
    return runs


def _in_comb(word: OcrWord, comb: Comb) -> bool:
    x, y, w, h = comb.box
    across = max(0, min(word.right, x + w) - max(word.left, x))
    down = max(0, min(word.bottom, y + h) - max(word.top, y))
    return across * down >= 0.5 * word.width * word.height


def _frame_keep(shape: tuple[int, ...], combs: Sequence[Comb], dpi: int) -> np.ndarray:
    """False on the walls and edges of rows of boxes and their soft edges."""
    keep = np.ones(shape[:2], bool)
    pad = max(2, round(COMB_PAD * dpi) + 1)
    for comb in combs:
        for x, y, w, h in comb.frame:
            keep[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad] = False
    return keep


def _cell_inks(image: np.ndarray, comb: Comb, keep: np.ndarray, grow: int) -> list[_Ink]:
    """The print in each box of a row, left to right; empty boxes are left out."""
    inks = []
    for x, y, w, h in comb.cells:
        x0, y0, x1, y1 = _clip((x, y, x + w, y + h), image.shape)
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        inside = keep[y0:y1, x0:x1]
        if not inside.any():
            continue
        paper = np.median(image[y0:y1, x0:x1][inside], axis=0)
        ink = _ink(image, (x0, y0, x1, y1), 0, grow, keep, paper)
        box = ink.box() if ink is not None else None
        if ink is None or box is None:
            continue
        tall, wide = box[3] - box[1], box[2] - box[0]
        if (int(ink.core.sum()) >= INK_SHARE * (x1 - x0) * (y1 - y0)
                and (tall >= INK_TALL * (y1 - y0) or wide >= INK_TALL * (x1 - x0))):
            inks.append(ink)
    return inks


def _boxed(image: np.ndarray, words: Sequence[OcrWord], lifted: Mapping[int, Placed],
           dpi: int, grow: int) -> list[tuple[Comb, list[int], list[_Ink]]]:
    """Rows of boxes holding lifted words, with those words and the print in each filled
    box. A row counts only when it has as many filled boxes as its words have characters
    (letters side by side can look like a row of boxes)."""
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    found = []
    for comb in find_combs(gray, dpi):
        inside = sorted((i for i in lifted if _in_comb(words[i], comb)),
                        key=lambda i: words[i].left)
        chars = sum(1 for i in inside for ch in words[i].text if not ch.isspace())
        if not chars:
            continue
        inks = _cell_inks(image, comb, _frame_keep(image.shape, [comb], dpi), grow)
        if len(inks) == chars:
            found.append((comb, inside, inks))
    return found


def _spare(shape: tuple[int, ...], words: Sequence[OcrWord], drawn: set[int],
           keep: np.ndarray | None) -> np.ndarray:
    """``keep`` (or everything) less the boxes of the words left in the picture, so erasing
    the words beside them takes nothing of theirs; the drawn words' own boxes stay open."""
    spared = np.zeros(shape[:2], bool)
    for n, word in enumerate(words):
        if n not in drawn:
            spared[max(0, word.top):word.bottom, max(0, word.left):word.right] = True
    for n in drawn:
        word = words[n]
        spared[max(0, word.top):word.bottom, max(0, word.left):word.right] = False
    return (keep if keep is not None else np.ones(shape[:2], bool)) & ~spared


def _points(box: tuple[int, int, int, int], dpi: int) -> tuple[float, float, float, float]:
    scale = POINTS / dpi
    return box[0] * scale, box[1] * scale, box[2] * scale, box[3] * scale


def _union(boxes: Sequence[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
            max(b[3] for b in boxes))


def _paper_size(image: np.ndarray, dpi: int, setup: PageSetup | None) -> tuple[float, float]:
    height, width = image.shape[:2]
    wide, tall = width / dpi, height / dpi
    if setup is not None and wide <= setup.width * FIT_PAPER and tall <= setup.height * FIT_PAPER:
        return max(wide, setup.width) * POINTS, max(tall, setup.height) * POINTS
    return wide * POINTS, tall * POINTS


def _weighted_median(values: Sequence[tuple[float, float]]) -> float:
    ordered = sorted(values)
    half = sum(weight for _, weight in ordered) / 2
    total = 0.0
    for value, weight in ordered:
        total += weight
        if total >= half:
            return value
    return ordered[-1][0]


@dataclass
class _Segment:
    indices: list[int]
    runs: list[MirrorRun]
    parts: list[tuple[str, float, _Ink]]  # each word's text, its reading's confidence, ink
    box: tuple[int, int, int, int]        # pixels: the letters' ink (or the words' boxes)
    comb: Comb | None = None

    @property
    def inks(self) -> list[_Ink]:
        return [ink for _, _, ink in self.parts]


def _comb_lines(segment: _Segment, image: np.ndarray, family: str, dpi: int
                ) -> list[MirrorLine] | None:
    """A row of boxes: each character drawn in its own box, or None when the reviewed text
    has more or fewer characters than there are filled boxes."""
    chars = [(ch, run.weak) for run in segment.runs for ch in run.text if not ch.isspace()]
    inks = segment.inks
    if len(chars) != len(inks):
        return None
    colour = _colour(image, inks)
    lines = []
    for (char, weak), ink in zip(chars, inks, strict=True):
        box = ink.box()
        assert box is not None
        fit = fontfit.fit(char, _points(box, dpi), family, False)
        lines.append(MirrorLine([MirrorRun(char, weak)], fit, colour))
    return lines


def build_page(image: np.ndarray, dpi: int, words: Sequence[OcrWord], text: PageText | None,
               setup: PageSetup | None = None, *, background: np.ndarray | None = None,
               from_file: bool = False, soften: float = 1.0,
               families: Sequence[str] | None = None) -> MirrorPage:
    """The mirror copy of one page.

    ``image``: the page picture the words were read on, at ``dpi``. ``text``: the reviewed
    text over its words (``mirror_text.reviewed_text``). ``background``: the page without
    its text, when the file gave one (a PDF page); otherwise the lifted letters are erased.
    ``soften``: how many pixels the print's edges are blurred over (an enlarged copy: its
    enlargement), so their soft edges are erased too."""
    image = _rgb(image)
    families = list(families or fontfit.installed()) or [fontfit.DEFAULT_FAMILY]
    ring = max(2, round(RING * dpi))  # pixels of paper measured around a word
    grow = max(1, round(soften))
    lifted = _lifted(words, text, from_file)
    boxed = [] if from_file else _boxed(image, words, lifted, dpi, grow)
    keep = _frame_keep(image.shape, [comb for comb, _, _ in boxed], dpi) if boxed else None
    in_boxes = {i for _, inside, _ in boxed for i in inside}
    shaped = None  # the page's font, chosen by the shapes of its letters
    if not from_file:
        lifted, shaped = _checked(image, words, lifted, in_boxes, ring, grow, soften, families)

    segments: list[_Segment] = []
    for comb, inside, inks in boxed:
        runs = _runs(inside, lifted)
        if "".join(r.text for r in runs).strip():
            boxes = [b for b in (ink.box() for ink in inks) if b is not None]
            segments.append(_Segment(inside, runs, [("", 100.0, ink) for ink in inks],
                                     _union(boxes), comb))
    rest = {i: item for i, item in lifted.items() if i not in in_boxes}
    chosen = [indices for indices in _segments(words, rest)
              if (from_file or not _stray(indices, words, lifted))
              and "".join(r.text for r in _runs(indices, rest)).strip()]
    bands: dict[int, tuple[int, int, int, int]] = {}
    if not from_file:
        bands = _bands(words)
        keep = _spare(image.shape, words, in_boxes | {i for c in chosen for i in c}, keep)
    measuring = fontfit.DEFAULT_FAMILY if fontfit.DEFAULT_FAMILY in families else families[0]
    for line in chosen:
        found: dict[int, tuple[str, float, _Ink]] = {}
        if not from_file:
            for n in line:
                word = words[n]
                ink = _ink(image, (word.left, word.top, word.right, word.bottom), ring, grow,
                           keep, within=bands.get(n))
                if ink is not None and ink.box() is not None:
                    found[n] = (rest[n].text, word.conf, ink)
        for indices in [line] if from_file else _by_size(line, found, dpi, measuring):
            runs = _runs(indices, rest)
            if not "".join(r.text for r in runs).strip():
                continue
            parts = [found[n] for n in indices if n in found]
            boxes = [b for b in (ink.box() for _, _, ink in parts) if b is not None]
            if not boxes:
                if not from_file:
                    continue  # nothing printed there to draw over
                boxes = [(words[n].left, words[n].top, words[n].right, words[n].bottom)
                         for n in indices]
            segments.append(_Segment(indices, runs, parts, _union(boxes)))
    segments.sort(key=lambda s: min((words[i].block, words[i].par, words[i].line,
                                     words[i].left) for i in s.indices))

    samples = [("".join(r.text for r in s.runs), _points(s.box, dpi)) for s in segments
               if s.comb is None]
    page_family = shaped or fontfit.choose_family(samples, families)
    lines: list[MirrorLine] = []
    line_of: dict[int, MirrorLine] = {}
    for segment in segments:
        made = None
        if segment.comb is not None:
            made = _comb_lines(segment, image, page_family, dpi)
        if made is None:
            made = [_line(segment, words, image, dpi, page_family, from_file)]
        lines += made
        for index in segment.indices:
            line_of[index] = made[-1]
    if text is not None:
        lines += _typed(text.typed, line_of, page_family)

    if background is None:
        background = _erase(image, [ink for s in segments for ink in s.inks], soften)
    width, height = _paper_size(image, dpi, setup)
    return MirrorPage(width, height, _rgb(background), image.shape[1] / dpi * POINTS,
                      image.shape[0] / dpi * POINTS, lines)


def _line(segment: _Segment, words: Sequence[OcrWord], image: np.ndarray, dpi: int,
          family: str, from_file: bool) -> MirrorLine:
    text = "".join(r.text for r in segment.runs)
    ink = _points(segment.box, dpi)
    if from_file:
        first = words[segment.indices[0]]
        own = fontfit.family_of(first.font) or family
        size = max((words[i].size for i in segment.indices), default=0.0) or None
        baseline = first.baseline * POINTS / dpi if first.baseline else None
        bold = max(words[i].weight for i in segment.indices) >= BOLD_WEIGHT
        fit = fontfit.fit(text, ink, own, bold, size=size, baseline=baseline)
        return MirrorLine(segment.runs, fit, first.color or DARK)
    # each word's own height gives a size and a baseline; the line takes the middle ones,
    # by letters and confidence, so a mark read wrongly in one word does not pull it off
    sizes: list[tuple[float, float]] = []
    baselines: list[tuple[float, float]] = []
    for part, conf, word_ink in segment.parts:
        box = word_ink.box()
        letters = sum(1 for ch in part if ch.isalnum())
        guess = fontfit.estimate(part, _points(box, dpi), family) if box and letters else None
        if guess is not None:
            weight = letters * max(conf, 1.0)
            sizes.append((guess[0], weight))
            baselines.append((guess[1], weight))
    size = _weighted_median(sizes) if sizes else None
    baseline = _weighted_median(baselines) if baselines else None
    if size is None:  # signs only (a dash): their height says little, their width more
        size = fontfit.size_across(text, ink, family) or max(1.0, ink[3] - ink[1])
    strokes = [(fontfit.stroke(i.core), int(i.core.sum())) for i in segment.inks]
    weight = sum(n for _, n in strokes)
    measured = sum(s * n for s, n in strokes) / weight if weight else 0.0
    bold = fontfit.is_bold(text, family, measured, size * dpi / POINTS)
    fit = fontfit.fit(text, ink, family, bold, size=size, baseline=baseline)
    return MirrorLine(segment.runs, fit, _colour(image, segment.inks))


def _typed(typed: Sequence[tuple[int | None, str]], line_of: dict[int, MirrorLine],
           family: str) -> list[MirrorLine]:
    """Paragraphs typed where nothing was read: a line under the line before them."""
    out: list[MirrorLine] = []
    below: dict[int, MirrorLine] = {}  # the last line typed under a line
    for after, text in typed:
        anchor = line_of.get(after) if after is not None else None
        if anchor is not None:
            anchor = below.get(id(anchor), anchor)
        if anchor is None:
            size = 10.0
            fit = fontfit.Fit(family, False, size, TYPED_MARGIN, TYPED_MARGIN + size, 0.0, 0.0)
            colour = DARK
        else:
            base = anchor.fit
            fit = fontfit.Fit(base.family, base.bold, base.size, base.x,
                              base.baseline + TYPED_STEP * base.size, 0.0, 0.0)
            colour = anchor.color
        line = MirrorLine([MirrorRun(text)], fit, colour)
        if after is not None and after in line_of:
            below[id(line_of[after])] = line
        out.append(line)
    return out


def preview(page: MirrorPage, dpi: float) -> np.ndarray:
    """A quick picture of the mirror page (RGB at ``dpi``), drawn with the same fonts and
    places Word is given; for checking how close the copy is (and for the review screen's
    mirror tab), not for output."""
    from PIL import Image, ImageDraw

    scale = dpi / POINTS
    size = (round(page.width * scale), round(page.height * scale))
    canvas = Image.new("RGB", size, (255, 255, 255))
    back = Image.fromarray(page.background).resize(
        (round(page.image_width * scale), round(page.image_height * scale)))
    canvas.paste(back, (0, 0))
    draw = ImageDraw.Draw(canvas)
    for line in page.lines:
        fit = line.fit
        face = fontfit.face(fit.family, fit.bold, max(1, round(fit.size * scale)))
        colour = tuple(int(line.color[i:i + 2], 16) for i in (0, 2, 4))
        x, y = fit.x * scale, fit.baseline * scale
        for char in line.text:
            draw.text((x, y), char, font=face, fill=colour, anchor="ls")
            x += face.getlength(char) * fit.scale / 100 + fit.spacing * scale
    return np.asarray(canvas)


@dataclass
class MirrorSource:
    """What one page of a record is mirrored from. The page picture is loaded only when its
    page is built, so a long record never holds all its pictures at once."""

    words: list[OcrWord]          # as read and stored (their indices are the text's refs)
    picture: Callable[[], tuple[np.ndarray, int]]  # the picture they were read on, its dpi
    steps: Sequence[str] = ()     # the reading's steps ("pdf-text:N", "enlarge:F", ...)
    pdf: Path | None = None       # the PDF the page came from, when it was one
    pdf_index: int = 0


def _soften(steps: Sequence[str]) -> float:
    """How many pixels an enlarged page's print is blurred over: its enlargement."""
    for step in steps:
        name, _, value = step.partition(":")
        if name == "enlarge":
            try:
                return max(1.0, float(value))
            except ValueError:
                break
    return 1.0


def _same(a: OcrWord, b: OcrWord) -> bool:
    return a.text == b.text and abs(a.left - b.left) <= 2 and abs(a.top - b.top) <= 2


def _from_file(source: MirrorSource, image: np.ndarray, dpi: int
               ) -> tuple[np.ndarray | None, list[OcrWord]]:
    """A PDF page's picture without its text, and its words: those stored, then the file's
    words no reading kept (inside a picture, say), which are drawn as they are."""
    words = list(source.words)
    if source.pdf is None or not any(step.startswith("pdf-text:") for step in source.steps):
        return None, words
    background, fresh = pdftext.page_text(source.pdf, source.pdf_index, dpi)
    if fresh is None or background.shape[:2] != image.shape[:2]:
        return None, words  # not as it was read: erase the stored words instead
    return background, words + [w for w in fresh if not any(_same(w, k) for k in words)]


def mirror_pages(sources: Sequence[MirrorSource], document: EditableDocument,
                 families: Sequence[str] | None = None) -> Iterator[MirrorPage]:
    """The mirror copy of a record, page by page: ``sources`` in page order, ``document``
    the reviewed version of its text."""
    texts = reviewed_text(document, {n: source.words for n, source in enumerate(sources)})
    for n, source in enumerate(sources):
        yield _build(source, texts, document, n, families)


def mirror_page(sources: Sequence[MirrorSource], document: EditableDocument, n: int,
                families: Sequence[str] | None = None) -> MirrorPage:
    """Page ``n`` of the mirror copy alone (only its picture is loaded)."""
    texts = reviewed_text(document, {i: source.words for i, source in enumerate(sources)})
    return _build(sources[n], texts, document, n, families)


def _build(source: MirrorSource, texts: Mapping[int, PageText], document: EditableDocument,
           n: int, families: Sequence[str] | None) -> MirrorPage:
    image, dpi = source.picture()
    background, words = _from_file(source, image, dpi)
    setups = document.page_setups
    setup = setups[n] if n < len(setups) else None
    return build_page(image, dpi, words, texts.get(n), setup, background=background,
                      from_file=background is not None, soften=_soften(source.steps),
                      families=families)
