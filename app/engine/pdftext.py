"""Words taken from a PDF page's own text (e-bills, e-statements), and the page without them.

A PDF made by a program carries its text: every character with its place, font, size and
colour. Taken from there the words are exactly right, so such pages are not read by OCR.
Pages are still read by OCR when their text is a scanner's invisible OCR layer, too little
to count (a scan with a page number added), or not mapped to letters (fonts without a
Unicode table), and when the page is turned (/Rotate).

The original file is only read. The page without its text (the background of a mirror
copy) is rendered from a copy held in memory.
"""

from __future__ import annotations

import ctypes
import logging
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.engine.ocr.base import OcrWord
from app.engine.pdfium import PDFIUM, page_picture

log = logging.getLogger(__name__)

ENGINE_LABEL = "PDF text"
MIN_CHARS = 20        # fewer visible characters: not a page of text
MANY_CHARS = 200      # this many: a page of text even over a page-size picture
SCAN_SHARE = 0.5      # a picture covering this share of the page may be the scanned page
BAD_SHARE = 0.02      # more characters without a letter than this: read the page by OCR
WORD_GAP = 0.2        # em: a wider gap between two characters starts a new word
LINE_GAP = 1.2        # em: a wider gap between two words on a baseline splits the line
SAME_LINE = 0.3       # em: baselines this close are one line
BLOCK_GAP = 0.9       # em: a line starting this close below a block's last line joins it
FLAT = 0.01           # a text matrix this close to upright is horizontal
INVISIBLE = (3, 7)    # render modes that draw nothing (an OCR layer, a clipping path)
WEIGHT_WORDS = (("extrabold", 800), ("ultrabold", 800), ("black", 900), ("heavy", 900),
                ("semibold", 600), ("demibold", 600), ("bold", 700), ("medium", 500),
                ("light", 300), ("thin", 200))
SPACES = {" ", "\t", "\r", "\n", "\u00a0", "\u2009", "\u202f"}


@dataclass
class _Char:
    text: str
    box: tuple[float, float, float, float]  # ink: x0, y0, x1, y1 in pixels (y down)
    span: tuple[float, float]               # x0, x1 of its advance (the loose box), pixels
    x: float                                # origin, pixels
    baseline: float
    em: float                               # font size in pixels
    style: tuple[str, float, int, str]      # font, size (pt), weight, colour


@dataclass
class _Word:
    chars: list[_Char]

    @property
    def text(self) -> str:
        return "".join(c.text for c in self.chars)

    @property
    def box(self) -> tuple[float, float, float, float]:
        boxes = [c.box for c in self.chars]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))

    @property
    def baseline(self) -> float:
        return self.chars[0].baseline

    @property
    def em(self) -> float:
        return max(c.em for c in self.chars)


class _Mapper:
    """Page space (points, y up) to the rendered bitmap's pixels (y down), as pdfium does."""

    def __init__(self, page: Any, size: tuple[int, int]) -> None:
        import pypdfium2.raw as raw

        width, height = size
        grain = 64  # device sizes scaled up so the integer results keep sub-pixel detail

        def device(x: float, y: float) -> tuple[float, float]:
            dx, dy = ctypes.c_int(), ctypes.c_int()
            raw.FPDF_PageToDevice(page.raw, 0, 0, width * grain, height * grain, 0, x, y,
                                  dx, dy)
            return dx.value / grain, dy.value / grain

        (x0, y0), (x1, y1) = device(0.0, 0.0), device(1000.0, 1000.0)
        self.sx, self.ox = (x1 - x0) / 1000.0, x0
        self.sy, self.oy = (y1 - y0) / 1000.0, y0

    def point(self, x: float, y: float) -> tuple[float, float]:
        return self.ox + self.sx * x, self.oy + self.sy * y


def _font_name(raw: Any, textpage: Any, index: int) -> str:
    size = raw.FPDFText_GetFontInfo(textpage, index, None, 0, None)
    if size <= 0:
        return ""
    buffer = ctypes.create_string_buffer(size)
    raw.FPDFText_GetFontInfo(textpage, index, buffer, size, None)
    return buffer.value.decode("utf-8", "replace")


def _weight(weight: int, name: str) -> int:
    """The font's weight (400 normal, 700 bold), from its name when the file does not say."""
    if weight > 0:
        return int(weight)
    style = name.rsplit("+", 1)[-1].lower()
    for word, value in WEIGHT_WORDS:
        if word in style:
            return value
    return 400


def _colour(raw: Any, textpage: Any, index: int) -> str:
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    if not raw.FPDFText_GetFillColor(textpage, index, r, g, b, a):
        return ""
    return f"{r.value:02X}{g.value:02X}{b.value:02X}"


def _unreadable(raw: Any, textpage: Any, index: int, char: str) -> bool:
    if raw.FPDFText_HasUnicodeMapError(textpage, index) == 1:
        return True
    category = unicodedata.category(char)
    return char == "\ufffd" or category in ("Co", "Cn") or (category == "Cc"
                                                           and char not in SPACES)


def _picture_share(page: Any) -> float:
    """The largest share of the page one picture covers."""
    import pypdfium2.raw as raw

    width, height = page.get_size()
    best = 0.0
    for i in range(raw.FPDFPage_CountObjects(page.raw)):
        obj = raw.FPDFPage_GetObject(page.raw, i)
        if raw.FPDFPageObj_GetType(obj) != raw.FPDF_PAGEOBJ_IMAGE:
            continue
        left, bottom, right, top = (ctypes.c_float() for _ in range(4))
        if raw.FPDFPageObj_GetBounds(obj, left, bottom, right, top):
            area = max(0.0, min(right.value, width) - max(left.value, 0.0)) \
                * max(0.0, min(top.value, height) - max(bottom.value, 0.0))
            best = max(best, area / max(1.0, width * height))
    return best


def _chars(page: Any, textpage: Any, size: tuple[int, int]) -> tuple[list[_Char | None], int,
                                                                     int]:
    """Visible upright characters (None for a break), and counts of visible / unreadable."""
    import pypdfium2.raw as raw

    mapper = _Mapper(page, size)
    scale = abs(mapper.sx)
    out: list[_Char | None] = []
    visible = bad = 0
    styles: dict[int, tuple[str, float, int, str]] = {}
    for i in range(raw.FPDFText_CountChars(textpage)):
        char = chr(raw.FPDFText_GetUnicode(textpage, i))
        if raw.FPDFText_IsGenerated(textpage, i) == 1 or char in SPACES:
            out.append(None)
            continue
        obj = raw.FPDFText_GetTextObject(textpage, i)
        if obj and raw.FPDFTextObj_GetTextRenderMode(obj) in INVISIBLE:
            out.append(None)
            continue
        visible += 1
        if _unreadable(raw, textpage, i, char):
            bad += 1
        if abs(raw.FPDFText_GetCharAngle(textpage, i)) > FLAT:
            out.append(None)  # turned text stays in the picture
            continue
        left, right, bottom, top = (ctypes.c_double() for _ in range(4))
        raw.FPDFText_GetCharBox(textpage, i, left, right, bottom, top)
        ox, oy = ctypes.c_double(), ctypes.c_double()
        raw.FPDFText_GetCharOrigin(textpage, i, ox, oy)
        key = int(ctypes.cast(obj, ctypes.c_void_p).value or 0) if obj else -1
        style = styles.get(key)
        if style is None:
            name = _font_name(raw, textpage, i)
            style = (name, round(float(raw.FPDFText_GetFontSize(textpage, i)), 2),
                     _weight(raw.FPDFText_GetFontWeight(textpage, i), name),
                     _colour(raw, textpage, i))
            styles[key] = style
        loose = raw.FS_RECTF()
        raw.FPDFText_GetLooseCharBox(textpage, i, loose)
        x0, y0 = mapper.point(left.value, top.value)
        x1, y1 = mapper.point(right.value, bottom.value)
        x, baseline = mapper.point(ox.value, oy.value)
        span = sorted((mapper.point(loose.left, 0.0)[0], mapper.point(loose.right, 0.0)[0]))
        out.append(_Char(char, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)),
                         (span[0], span[1]), x, baseline, style[1] * scale, style))
    return out, visible, bad


def _words(chars: list[_Char | None]) -> list[_Word]:
    words: list[_Word] = []
    current: list[_Char] = []
    for char in chars:
        if char is not None and current:
            last = current[-1]
            em = max(last.em, char.em, 1.0)
            if (abs(char.baseline - last.baseline) > SAME_LINE * em
                    or char.span[0] - last.span[1] > WORD_GAP * em
                    or char.x < last.x - 0.1 * em):
                words.append(_Word(current))
                current = []
        if char is None:
            if current:
                words.append(_Word(current))
            current = []
        else:
            current.append(char)
    if current:
        words.append(_Word(current))
    return [w for w in words if w.text.strip()]


def _lines(words: list[_Word]) -> list[list[_Word]]:
    """Words on one baseline, split where the gap between them is wide, left to right."""
    rows: list[list[_Word]] = []
    for word in sorted(words, key=lambda w: (w.baseline, w.box[0])):
        if rows and abs(word.baseline - rows[-1][0].baseline) <= SAME_LINE * word.em:
            rows[-1].append(word)
        else:
            rows.append([word])
    lines: list[list[_Word]] = []
    for row in rows:
        row.sort(key=lambda w: w.box[0])
        line = [row[0]]
        for word in row[1:]:
            if word.box[0] - line[-1].box[2] > LINE_GAP * max(word.em, line[-1].em):
                lines.append(line)
                line = []
            line.append(word)
        lines.append(line)
    return lines


def _box(line: list[_Word]) -> tuple[float, float, float, float]:
    boxes = [w.box for w in line]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _blocks(lines: list[list[_Word]]) -> list[list[list[_Word]]]:
    """Lines stacked one under the other (overlapping across) make one block of text."""
    blocks: list[list[list[_Word]]] = []
    for line in sorted(lines, key=lambda ln: (_box(ln)[1], _box(ln)[0])):
        x0, y0, x1, _ = _box(line)
        em = max(w.em for w in line)
        home = None
        for block in blocks:
            last = _box(block[-1])
            if (0 <= y0 - last[3] <= BLOCK_GAP * em and x0 < last[2] and last[0] < x1
                    and abs(max(w.em for w in block[-1]) - em) <= 0.25 * em):
                home = block
                break
        if home is None:
            blocks.append([line])
        else:
            home.append(line)
    return blocks


def _ocr_word(word: _Word, block: int, line: int, number: int) -> OcrWord:
    x0, y0, x1, y1 = word.box
    font, size, weight, colour = word.chars[0].style
    left, top = int(np.floor(x0)), int(np.floor(y0))
    return OcrWord(word.text, left, top, max(1, int(np.ceil(x1)) - left),
                   max(1, int(np.ceil(y1)) - top), 100.0, block, 1, line, number,
                   font=font, size=size, weight=weight, color=colour,
                   baseline=round(word.baseline, 2))


def page_words(page: Any, size: tuple[int, int]) -> list[OcrWord] | None:
    """The words of an open pdfium page, in pixels of its rendering at ``size`` (w, h).

    None when the page should be read by OCR instead (see the module notes).
    """
    if page.get_rotation() % 360:
        return None
    textpage = page.get_textpage()
    try:
        chars, visible, bad = _chars(page, textpage.raw, size)
    finally:
        textpage.close()
    if visible < MIN_CHARS or bad > BAD_SHARE * visible:
        return None
    if visible < MANY_CHARS and _picture_share(page) >= SCAN_SHARE:
        return None
    words: list[OcrWord] = []
    for b, block in enumerate(_blocks(_lines(_words(chars))), start=1):
        for n, line in enumerate(block, start=1):
            words += [_ocr_word(word, b, n, k) for k, word in enumerate(line, start=1)]
    return words or None


def _flat(obj: Any) -> bool:
    import pypdfium2.raw as raw

    matrix = raw.FS_MATRIX()
    if not raw.FPDFPageObj_GetMatrix(obj, matrix):
        return True
    a, b, c, d = matrix.a, matrix.b, matrix.c, matrix.d
    scale = max(abs(a), abs(d), 1e-6)
    return a > 0 and d > 0 and abs(b) <= FLAT * scale and abs(c) <= FLAT * scale


def _drop_text(container: Any, form: bool) -> int:
    """Remove upright text objects from a page (or a form object inside it)."""
    import pypdfium2.raw as raw

    count = raw.FPDFFormObj_CountObjects if form else raw.FPDFPage_CountObjects
    get = raw.FPDFFormObj_GetObject if form else raw.FPDFPage_GetObject
    removed = 0
    for i in reversed(range(count(container))):
        obj = get(container, i)
        kind = raw.FPDFPageObj_GetType(obj)
        if kind == raw.FPDF_PAGEOBJ_FORM:
            removed += _drop_text(obj, True)
        elif kind == raw.FPDF_PAGEOBJ_TEXT and _flat(obj):
            gone = (raw.FPDFFormObj_RemoveObject(container, obj) if form
                    else raw.FPDFPage_RemoveObject(container, obj))
            if gone:
                raw.FPDFPageObj_Destroy(obj)
                removed += 1
    return removed


def render_without_text(path: Path, index: int, dpi: int) -> np.ndarray:
    """Page ``index`` of the PDF at ``path`` rendered at ``dpi`` with its upright text taken
    out (RGB). The file is read into memory; nothing is written back."""
    import pypdfium2 as pdfium

    with PDFIUM:
        pdf = pdfium.PdfDocument(path.read_bytes())
        try:
            page = pdf[index]
            try:
                removed = _drop_text(page.raw, False)
                log.debug("pdf page without text: %d text objects taken out", removed)
                image = page_picture(page, dpi / 72)
            finally:
                page.close()
        finally:
            pdf.close()
    return image if image.ndim == 3 else np.stack([image] * 3, axis=2)


def safe_page_words(page: Any, size: tuple[int, int]) -> list[OcrWord] | None:
    """:func:`page_words`, or None (read the page by OCR) when the text cannot be taken."""
    import pypdfium2 as pdfium

    try:
        return page_words(page, size)
    except (OSError, ValueError, ctypes.ArgumentError, pdfium.PdfiumError):
        log.warning("a PDF page's own text could not be taken; reading it by OCR")
        return None


def page_text(path: Path, index: int, dpi: int) -> tuple[np.ndarray, list[OcrWord] | None]:
    """Page ``index`` rendered at ``dpi`` without its upright text (:func:`render_without_text`)
    and the words taken out, placed on that picture (None: the page was read by OCR)."""
    import pypdfium2 as pdfium

    background = render_without_text(path, index, dpi)
    with PDFIUM:
        pdf = pdfium.PdfDocument(path.read_bytes())
        try:
            page = pdf[index]
            try:
                words = safe_page_words(page, (background.shape[1], background.shape[0]))
            finally:
                page.close()
        finally:
            pdf.close()
    return background, words


def read_page(path: Path, index: int, dpi: int) -> tuple[np.ndarray, list[OcrWord] | None]:
    """Page ``index`` rendered at ``dpi`` and its own words (None: read it by OCR)."""
    import pypdfium2 as pdfium

    with PDFIUM:
        pdf = pdfium.PdfDocument(str(path))
        try:
            page = pdf[index]
            try:
                image = page_picture(page, dpi / 72)
                words = safe_page_words(page, (image.shape[1], image.shape[0]))
            finally:
                page.close()
        finally:
            pdf.close()
    return image, words
