"""Processing pipeline: preprocess -> OCR -> layout -> save.

Also a command-line tool:

    python -m app.engine.pipeline scan.png --lang eng+fil --out out.docx [--txt out.txt]
    python -m app.engine.pipeline bill.pdf --mirror --out bill.docx [--pdf bill-copy.pdf]
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np

from app.engine import idcard, imageio, pdftext
from app.engine.blank import is_blank
from app.engine.combs import Comb, comb_words, erase_combs, find_combs, squeeze
from app.engine.document import EditableDocument, Picture, PictureMap, document_from_layout
from app.engine.drawing import Drawn, off_drawn, trace_lines
from app.engine.figures import (
    CONFIDENT_WORD,
    DEFAULT_DPI,
    Figure,
    crop_figure,
    detect_figures,
    drop_covered_words,
    drop_tall_signs,
    save_picture,
)
from app.engine.forms import (
    FORM_LINES,
    MISSED_CONF,
    drop_form_junk,
    erase_fill_lines,
    flip_dark_bars,
    form_rows,
    join_bar_pieces,
    off_bars,
    unread_text,
)
from app.engine.layout import FormMarks, PageLayout, build_page_layout
from app.engine.ocr.base import (
    EngineUnavailableError,
    OcrEngine,
    OcrPageResult,
    OcrWord,
    Orientation,
)
from app.engine.preprocess import (
    MIN_OSD_CONFIDENCE,
    PreprocessOptions,
    PreprocessResult,
    preprocess,
    reading_copy,
    reading_scale,
    rotate_right_angle,
    to_gray,
)
from app.engine.tables import detect_tables, erase_rules

if TYPE_CHECKING:  # the Word writers are loaded only by the command line
    from app.engine.exporters.docx_exporter import DocxMetadata

DEFAULT_LANGUAGES = "eng+fil"
DEFAULT_THRESHOLD = 70.0
CUT_EDGE = 0.1  # inches (or half the word's height): a word this close to a side may be cut
EDGE_TOUCH = 0.005  # inches (at least 1 px): a word this close to a side touches it
TURN_CHECK = 2000  # px: a page is read at most this large to see which way up reads better
LEGIBLE_CONF = 60.0  # a word read this surely, with 3+ letters or digits, counts as legible
ID_MODEL = "eng_id"  # English trained on ID print (tools/id_training), used on ID pages
PRINT_MODEL = "eng_print"  # English trained on small print (tools/print_training): bills,
                           # statements, receipts; reads the text of pages with small print
LARGE_PRINT = 2.5  # read again for small print, words this many times taller than its usual
                   # word are large print: kept where the page read as it is found sure text
BOXED_SHARE = 0.3  # a word this much inside rows of boxes was read from them
ROW_SHARE = 0.5  # words sharing this much of the smaller height sit on one row

ProgressCallback = Callable[[int, int], None]


@dataclass
class PipelineOptions:
    """Everything that controls how a page is processed."""

    languages: str = DEFAULT_LANGUAGES
    preprocess: PreprocessOptions = field(default_factory=PreprocessOptions)
    confidence_threshold: float = DEFAULT_THRESHOLD
    detect_tables: bool = True
    detect_figures: bool = True  # copy logos, seals, banners and photos as pictures
    clean_forms: bool = True     # ignore dotted fill-in lines, read headings on dark bars
    read_ids: bool = True        # passports and ID cards: no form clean-up, MRZ checked
    skip_blank: bool = True      # blank pages (backs of two-sided scans) are not read


@dataclass
class PageResult:
    """One processed page: the corrected display image, OCR words and rebuilt layout."""

    page_index: int
    display_image: np.ndarray
    ocr: OcrPageResult
    layout: PageLayout
    steps: list[str]
    dpi: int | None = None  # the file's own, or estimated for photos; None: assume 300
    seconds: float = 0.0
    figures: list[Figure] = field(default_factory=list)
    blank: bool = False  # found blank: not read


def process_page(page: imageio.PageImage, engine: OcrEngine, options: PipelineOptions,
                 page_index: int = 0) -> PageResult:
    """Clean, OCR and lay out a single page."""
    started = time.perf_counter()
    from_file = page.words is not None  # a PDF page's own text: exact, nothing to read
    steps_wanted = options.preprocess
    if from_file:  # its words sit on the page as rendered: keep the page's geometry
        steps_wanted = dataclasses.replace(steps_wanted, auto_rotate=False, find_paper=False,
                                           deskew=False, crop_borders=False)
    prep: PreprocessResult = preprocess(page.image, steps_wanted,
                                        checked_orientation(engine, options.languages),
                                        dpi=page.dpi)
    dpi = prep.dpi or page.dpi  # an enlarged page: its new resolution
    ocr_input = prep.ocr_image
    gray = to_gray(prep.display)
    if options.skip_blank and not from_file and is_blank(gray, dpi or DEFAULT_DPI):
        # the back of a two-sided scan: nothing to read, the page itself is kept
        prep.steps.append("blank")
        height, width = ocr_input.shape[:2]
        ocr = OcrPageResult(page_index=page_index, width=width, height=height,
                            languages=options.languages, engine=engine.version(), words=[],
                            rotation=prep.rotation, skew=prep.skew)
        layout = build_page_layout([], width, height, page_index, [], [],
                                   dpi=dpi or DEFAULT_DPI, skew=prep.skew)
        return PageResult(page_index=page_index, display_image=prep.display, ocr=ocr,
                          layout=layout, steps=prep.steps, dpi=dpi,
                          seconds=time.perf_counter() - started, blank=True)
    # rows of little boxes, one character in each; found before table rules are erased,
    # which can take the boxes' edges with them
    combs: list[Comb] = (find_combs(ocr_input, dpi or DEFAULT_DPI)
                         if options.clean_forms and not from_file else [])
    tables = []
    if options.detect_tables:
        tables = detect_tables(gray)
        ocr_input = erase_rules(ocr_input, gray, tables)
    fill_lines: list[tuple[int, int, int, int]] = []
    bars: list[tuple[int, int, int, int]] = []
    on_bars: list[tuple[int, int, int, int]] = []  # the white words printed on them
    bar_shapes: list[Drawn] = []  # their outlines, to draw them as printed
    plain_input = ocr_input  # before the form clean-up, for ID pages
    if options.clean_forms:
        ocr_input = erase_combs(ocr_input, combs, dpi or DEFAULT_DPI)
        ocr_input, fill_lines = erase_fill_lines(ocr_input, dpi or DEFAULT_DPI)
        ocr_input, bars, on_bars, bar_shapes = flip_dark_bars(ocr_input, gray,
                                                              dpi or DEFAULT_DPI)
        fill_lines = off_bars(fill_lines, bars)  # a bar's own edge is not a fill-in line
        # white digits on a bar were outlines before it was turned: "000" is not three boxes
        clear = set(off_bars([comb.box for comb in combs], bars))
        combs = [comb for comb in combs if comb.box in clear]
        prep.steps.extend(f"{name}:{n}" for name, n in (("boxes", len(combs)),
                                                        ("fill-lines", len(fill_lines)),
                                                        ("dark-bars", len(bars))) if n)
    # small print (a bill, a statement), or a page enlarged from a small picture
    scale = 1.0 if from_file else reading_scale(gray)
    small = not from_file and (scale > 1.0 or any(s.startswith("enlarge:") for s in prep.steps))

    def read(image: np.ndarray, languages: str, larger: float = 1.0) -> list[OcrWord]:
        return read_words(engine, image, languages, dpi, larger, gray, prep, steps_wanted,
                          turned=bool(bars))

    if from_file:
        words = list(page.words or [])
        prep.steps.append(f"pdf-text:{len(words)}")
    else:
        words = read(ocr_input, options.languages)
    # the page as read plainly tells what it is (an ID) and which large print is text;
    # small print is read again below for its text
    plain = words
    kind = idcard.kind_of([w.text for w in words], form=len(fill_lines) >= FORM_LINES
                          ) if options.read_ids and not from_file else None
    if small and not kind:
        better = model_languages(engine, options.languages, PRINT_MODEL)
        if scale > 1.0:
            prep.steps.append(f"read-enlarged:{scale:.2f}")
        if better != options.languages:
            prep.steps.append(f"model:{PRINT_MODEL}")
        if scale > 1.0 or better != options.languages:
            words = large_print_checked(read(ocr_input, better, scale), plain)
    if kind:
        prep.steps.append(f"id:{kind}")
        languages = id_languages(engine, options.languages)
        again = languages != options.languages
        if again:
            prep.steps.append(f"model:{ID_MODEL}")
        if fill_lines or bars or combs:  # the pattern behind an ID's text is not a form's
            ocr_input, fill_lines, bars, on_bars, bar_shapes = plain_input, [], [], [], []
            combs = []
            prep.steps[:] = [s for s in prep.steps
                             if not s.startswith(("boxes:", "fill-lines:", "dark-bars:"))]
            again = True
        if again:
            words = read(ocr_input, languages)
        mrz_language = ID_MODEL if ID_MODEL in languages.split("+") else idcard.MRZ_LANGUAGE
        words, mrz = idcard.read_mrz(engine, (gray, ocr_input), words, mrz_language)
        if mrz is not None:
            prep.steps.append("mrz:ok" if mrz.valid else "mrz:unsure")
    is_form = not kind and len(fill_lines) >= FORM_LINES
    if is_form and not from_file:  # the file's own words are whole and complete
        found = read_again(engine, ocr_input, unread_text(ocr_input, words, dpi or DEFAULT_DPI),
                           options.languages, dpi)
        # print the engine passed over: what it read surely stays (a piece cut out may hold
        # part of a word), its unsure guesses there give way
        sure = [w for w in words if w.conf >= MISSED_CONF]
        found = [f for f in found if not any(_overlap(f, w) for w in sure)]
        if found:
            words = [w for w in words
                     if w.conf >= MISSED_CONF or not any(_overlap(w, f) for f in found)] + found
            prep.steps.append(f"read-again:{len(found)}")
        words = join_bar_pieces(words, on_bars)    # "EM PLOYM E NT" read on a dark bar
        words = drop_form_junk(words, fill_lines)  # dot leftovers, photo-box corners
    if combs:  # what was read in the boxes gives way to the boxes read one by one
        boxed, done = read_combs(engine, ocr_input, combs, options.languages, dpi)
        words = put_boxed(words, boxed, done)
    if is_form:
        words = form_rows(words)  # the engine reads a form's labels column by column
    if not from_file:  # a logo read as signs ("@,") is not text; its picture may be copied
        words = drop_tall_signs(words, dpi)
    figures: list[Figure] = []
    if options.detect_figures:
        # on a form a dark bar is a section heading; elsewhere it may be a banner (a picture)
        figures = detect_figures(prep.display, words, tables, dpi,
                                 text_boxes=bars if is_form else ())
        words = drop_covered_words(words, figures)  # junk read from seals and banners
    drawn: list[Drawn] = []
    if is_form:  # rules, boxes and bars drawn as printed; a solid rule is not a fill-in line
        keep_out = [(w.left, w.top, w.width, w.height) for w in words]
        keep_out += [(t.left, t.top, t.width, t.height) for t in tables]
        keep_out += [(f.left, f.top, f.width, f.height) for f in figures]
        lines, line_mask = trace_lines(gray, dpi or DEFAULT_DPI, keep_out, bar_shapes)
        fill_lines = off_drawn(fill_lines, line_mask, dpi or DEFAULT_DPI)
        drawn = bar_shapes + lines
        if lines:
            prep.steps.append(f"drawn-lines:{len(lines)}")
    height, width = ocr_input.shape[:2]
    words = mark_cut_words(words, width, dpi or DEFAULT_DPI)
    ocr = OcrPageResult(page_index=page_index, width=width, height=height,
                        languages=options.languages,
                        engine=pdftext.ENGINE_LABEL if from_file else engine.version(),
                        words=words,
                        rotation=prep.rotation, skew=prep.skew)
    layout = build_page_layout(words, width, height, page_index, tables, figures,
                               dpi=dpi or DEFAULT_DPI, skew=prep.skew,
                               form=FormMarks(fill_lines, on_bars, drawn) if is_form else None)
    return PageResult(page_index=page_index, display_image=prep.display, ocr=ocr, layout=layout,
                      steps=prep.steps, dpi=dpi, seconds=time.perf_counter() - started,
                      figures=figures)


def read_words(engine: OcrEngine, image: np.ndarray, languages: str, dpi: int | None,
               scale: float, gray: np.ndarray, prep: PreprocessResult,
               options: PreprocessOptions, turned: bool = False) -> list[OcrWord]:
    """The words on ``image`` (the page cleaned up for reading), their boxes on it. With
    ``scale`` over 1 (small print) they are read from a copy that many times larger: made
    again from ``gray`` before the clean-up (:func:`reading_copy`) for a scan, or ``image``
    itself enlarged for a page already enlarged from a small picture (a photo sent through a
    chat app), whose blur and JPEG blocks would only be enlarged with it. ``turned``: the
    form clean-up turned dark bars to black on white; they are turned again on the copy."""
    if scale <= 1.0:
        return engine.recognize(image, languages, dpi=dpi)
    if any(step.startswith("enlarge:") for step in prep.steps):
        big = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    else:
        big = reading_copy(gray, image, prep.ocr_image, scale, options)
        if turned:  # the white letters on dark bars, from the enlarged greyscale
            larger = cv2.resize(gray, (big.shape[1], big.shape[0]), interpolation=cv2.INTER_CUBIC)
            big = flip_dark_bars(big, larger, round((dpi or DEFAULT_DPI) * scale))[0]
    read = engine.recognize(big, languages, dpi=round((dpi or DEFAULT_DPI) * scale))
    return [_shrunk(word, scale) for word in read]


def large_print_checked(words: list[OcrWord], plain: Sequence[OcrWord]) -> list[OcrWord]:
    """``words`` (the page read again for its small print) without the large print that
    ``plain`` (the page read as it is) found no sure text at: the big letters of a poster or
    a logo, read as text only on the larger copy or with the model for small print, stay in
    the picture. Large print read surely both times (a heading) is kept as read again."""
    if not words:
        return words
    limit = LARGE_PRINT * float(np.median([w.height for w in words]))
    sure = [w for w in plain if w.conf >= CONFIDENT_WORD]
    return [w for w in words if w.height <= limit or any(_overlap(w, s) for s in sure)]


def _shrunk(word: OcrWord, scale: float) -> OcrWord:
    """``word`` read on a page ``scale`` times larger, placed on the page itself."""
    left, top = round(word.left / scale), round(word.top / scale)
    right, bottom = round(word.right / scale), round((word.top + word.height) / scale)
    return dataclasses.replace(word, left=left, top=top, width=max(1, right - left),
                               height=max(1, bottom - top))


def id_languages(engine: OcrEngine, languages: str) -> str:
    """The languages an ID page is read with: English trained on ID print in place of
    English when that model is installed, else ``languages`` as they are."""
    return model_languages(engine, languages, ID_MODEL)


def model_languages(engine: OcrEngine, languages: str, model: str) -> str:
    """``languages`` with ``model`` (an English model trained further) in place of English
    when that model is installed, else as they are."""
    try:
        installed = model in engine.available_languages()
    except EngineUnavailableError:  # no language list: read as before
        installed = False
    if not installed:
        return languages
    return "+".join(model if lang == "eng" else lang for lang in languages.split("+"))


def checked_orientation(engine: OcrEngine,
                        languages: str) -> Callable[[np.ndarray], Orientation]:
    """The engine's guess of how far a page is turned, kept only when the page reads better
    turned that way. The guess alone is easily fooled: a passport photographed open, its
    facing page printed sideways, was taken for upside down and came out as junk."""
    def detect(image: np.ndarray) -> Orientation:
        found = engine.detect_orientation(image)
        if found.rotate not in (90, 180, 270) or found.confidence < MIN_OSD_CONFIDENCE:
            return found
        scale = TURN_CHECK / max(image.shape[:2])
        small = image if scale >= 1 else cv2.resize(image, None, fx=scale, fy=scale,
                                                     interpolation=cv2.INTER_AREA)
        as_is = _legible(engine.recognize(small, languages))
        turned = _legible(engine.recognize(rotate_right_angle(small, found.rotate), languages))
        return found if turned > as_is else Orientation(0, found.confidence)
    return detect


def _legible(words: list[OcrWord]) -> int:
    """Words read surely, with at least three letters or digits."""
    return sum(1 for w in words
               if w.conf >= LEGIBLE_CONF and sum(ch.isalnum() for ch in w.text) >= 3)


def read_again(engine: OcrEngine, image: np.ndarray, boxes: list[tuple[int, int, int, int]],
               languages: str, dpi: int | None) -> list[OcrWord]:
    """Read pieces of the page again, all in one call: each piece is cut out and stacked on a
    blank strip, and the words found are moved back to where they are on the page. Only
    words read surely enough (``MISSED_CONF``) are kept."""
    if not boxes:
        return []
    gap = max(20, (dpi or DEFAULT_DPI) // 8)
    strip = np.full((sum(h for _, _, _, h in boxes) + gap * (len(boxes) + 1),
                     max(w for _, _, w, _ in boxes) + 2 * gap), 255, np.uint8)
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    places = []
    y = gap
    for x0, y0, w, h in boxes:
        strip[y:y + h, gap:gap + w] = gray[y0:y0 + h, x0:x0 + w]
        places.append((y, y + h, x0 - gap, y0 - y))
        y += h + gap
    found = []
    for word in engine.recognize(strip, languages, dpi=dpi):
        middle = word.top + word.height / 2
        place = next((p for p in places if p[0] <= middle < p[1]), None)
        if place is None or word.conf < MISSED_CONF \
                or not any(ch.isalnum() for ch in word.text):
            continue
        found.append(dataclasses.replace(word, left=word.left + place[2],
                                         top=word.top + place[3]))
    return found


def read_combs(engine: OcrEngine, image: np.ndarray, combs: list[Comb], languages: str,
               dpi: int | None) -> tuple[list[OcrWord], list[Comb]]:
    """The characters in rows of boxes, read in one call: each row's characters are set side
    by side (:func:`app.engine.combs.squeeze`) and the rows stacked on a blank strip.

    Also returns the rows whose page reading these words replace: the rows read, and the
    empty ones (whatever was read there was their walls). A row with writing that gives
    nothing here keeps the page reading.
    """
    rows = [(comb, *squeeze(image, comb)) for comb in combs]
    done = [comb for comb, _, places in rows if not places]
    rows = [row for row in rows if row[2]]
    if not rows:
        return [], done
    gap = max(20, (dpi or DEFAULT_DPI) // 8)
    strip = np.full((sum(img.shape[0] for _, img, _ in rows) + gap * (len(rows) + 1),
                     max(img.shape[1] for _, img, _ in rows) + 2 * gap), 255, np.uint8)
    spans = []
    y = gap
    for _, img, _ in rows:
        strip[y:y + img.shape[0], gap:gap + img.shape[1]] = img
        spans.append((y, y + img.shape[0]))
        y += img.shape[0] + gap
    read = engine.recognize(strip, languages, dpi=dpi)
    words = []
    for (comb, _, places), (top, bottom) in zip(rows, spans, strict=True):
        mine = [dataclasses.replace(w, left=w.left - gap, top=w.top - top)
                for w in read if top <= w.center[1] < bottom]
        found = comb_words(comb, mine, places)
        if found:
            words += found
            done.append(comb)
    return words, done


def put_boxed(words: list[OcrWord], boxed: list[OcrWord], combs: list[Comb]) -> list[OcrWord]:
    """The page's words with whatever was read inside ``combs`` replaced by ``boxed``.

    A boxed word joins the line of the nearest word beside it (its label, usually), so the
    reading order holds; with none beside it, it takes the place of what was read there.
    """
    def row_of(word: OcrWord) -> int | None:
        """The row of boxes the word was read in: it lies mostly in rows of boxes (a reading
        can run across several), this one holding the largest part of it."""
        inside = []
        for x, y, w, h in (c.box for c in combs):
            across = min(word.right, x + w) - max(word.left, x)
            down = min(word.bottom, y + h) - max(word.top, y)
            inside.append(max(0, across) * max(0, down))
        if sum(inside) < BOXED_SHARE * word.width * word.height:
            return None
        return max(range(len(combs)), key=inside.__getitem__)

    def on_line(word: OcrWord, line: OcrWord) -> OcrWord:
        return dataclasses.replace(word, block=line.block, par=line.par, line=line.line,
                                   word=line.word)

    out: list[OcrWord] = []
    replaced: dict[int, tuple[int, OcrWord]] = {}  # row of boxes -> where its reading was
    for word in words:
        row = row_of(word)
        if row is None:
            out.append(word)
        elif row not in replaced:
            replaced[row] = (len(out), word)
    placed: list[tuple[int, OcrWord]] = []  # (index to insert at, word)
    alone: list[OcrWord] = []
    for word in boxed:
        beside = [w for w in out if min(w.bottom, word.bottom) - max(w.top, word.top)
                  >= ROW_SHARE * min(w.height, word.height)]
        row = row_of(word)
        if beside:
            near = min(beside, key=lambda w, word=word: max(w.left - word.right,
                                                            word.left - w.right, 0))
            placed.append((out.index(near) + 1, on_line(word, near)))
        elif row is not None and row in replaced:
            index, first = replaced[row]
            placed.append((index, on_line(word, first)))
        else:
            block = max((w.block for w in words), default=0) + 1 + len(alone)
            alone.append(dataclasses.replace(word, block=block, par=1, line=1, word=1))
    for index, word in sorted(placed, key=lambda p: p[0], reverse=True):
        out.insert(index, word)
    return out + alone


def mark_cut_words(words: list[OcrWord], width: int, dpi: int) -> list[OcrWord]:
    """Mark words at the left or right side of the image: a photo that cut the paper off may
    have cut letters off them too ("HARACTER" on a bar running off the photo). Automatic
    correction puts the letters back when the word lists allow. A word whose ink touches the
    side is checked by a person even when it reads as a real word ("ORT" of "PASSPORT")."""
    touch = max(1, round(EDGE_TOUCH * dpi))
    marked = []
    for word in words:
        near = max(CUT_EDGE * dpi, word.height / 2)
        cut = "start" if word.left <= near else "end" if word.right >= width - near else ""
        if cut:
            at_edge = word.left <= touch if cut == "start" else word.right >= width - touch
            word = dataclasses.replace(word, cut=cut, at_edge=at_edge)
        marked.append(word)
    return marked


def _overlap(a: OcrWord, b: OcrWord) -> bool:
    """True if two word boxes overlap by more than a third of the smaller one."""
    w = min(a.right, b.right) - max(a.left, b.left)
    h = min(a.bottom, b.bottom) - max(a.top, b.top)
    return w > 0 and h > 0 and w * h > min(a.width * a.height, b.width * b.height) / 3


def save_pictures(result: PageResult, root: Path, folder: str, page: int | str) -> PictureMap:
    """Cut each picture out of the page and save it as ``root/folder/<page>-picture-K``.

    ``page`` is a page number (``page-NNN``) or the page's own file name stem.

    Returns the saved pictures keyed by (page index, figure index), with paths relative to
    ``root``, ready for :func:`document_from_layout`.
    """
    dpi = result.dpi or DEFAULT_DPI
    saved: dict[tuple[int, int], Picture] = {}
    for n, figure in enumerate(result.figures):
        name = f"page-{page:03d}" if isinstance(page, int) else page
        stem = f"{name}-picture-{n + 1}"
        path = save_picture(crop_figure(result.display_image, figure),
                            root / folder / stem if folder else root / stem, dpi)
        saved[(result.page_index, n)] = Picture(
            path=path.relative_to(root).as_posix(), width=figure.width, height=figure.height,
            dpi=dpi)
    return saved


def process_file(path: Path, engine: OcrEngine, options: PipelineOptions,
                 progress: ProgressCallback | None = None) -> list[PageResult]:
    """Process every page of an image or PDF file."""
    pages = imageio.load_pages(path)
    results: list[PageResult] = []
    for n, page in enumerate(pages):
        if progress:
            progress(n, len(pages))
        results.append(process_page(page, engine, options, page_index=n))
    if progress:
        progress(len(pages), len(pages))
    return results


def build_document(results: list[PageResult], threshold: float,
                   pictures: PictureMap | None = None) -> EditableDocument:
    """Editable document for all processed pages (with saved pictures, if given)."""
    return document_from_layout([r.layout for r in results], threshold, pictures)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.engine.pipeline",
        description="OCR a scan (JPG, PNG, TIFF, WebP or PDF) straight to an editable Word file.")
    parser.add_argument("input", type=Path, help="scan to read")
    parser.add_argument("--out", type=Path, help="output .docx (default: next to the input)")
    parser.add_argument("--txt", type=Path, help="also write plain text here")
    parser.add_argument("--lang", default=DEFAULT_LANGUAGES, help="e.g. eng, fil, eng+fil, ceb")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                        help="words below this confidence are highlighted (0-100)")
    parser.add_argument("--title", default="", help="document title property")
    parser.add_argument("--mirror", action="store_true",
                        help="write a mirror copy: each page its own picture with the text "
                             "laid over it where it was printed")
    parser.add_argument("--pdf", type=Path, help="with --mirror: also write the mirror copy as "
                                                 "a PDF here")
    parser.add_argument("--pdfa", type=Path, help="also write an archive PDF (PDF/A-3b: page "
                                                  "pictures, the text behind them, the input "
                                                  "file attached) here")
    for step in ("auto-rotate", "find-paper", "deskew", "crop-borders", "denoise", "contrast",
                 "threshold"):
        parser.add_argument(f"--no-{step}", action="store_true", help=f"skip the {step} step")
    parser.add_argument("--no-tables", action="store_true", help="skip ruled-table detection")
    parser.add_argument("--no-forms", action="store_true",
                        help="keep dotted fill-in lines and do not read headings on dark bars")
    parser.add_argument("--no-pictures", action="store_true",
                        help="do not copy logos, seals or other pictures into the Word file")
    return parser.parse_args(argv)


def _print_progress(done: int, total: int) -> None:
    if done < total:
        print(f"page {done + 1}/{total}", file=sys.stderr)


def _export_mirror(source: Path, results: list[PageResult], document: EditableDocument,
                   out: Path, meta: DocxMetadata, template: Path, pdf_out: Path | None) -> None:
    from app.engine.exporters.mirror_docx import export_mirror_docx, footer_note
    from app.engine.exporters.mirror_pdf import MirrorPdf
    from app.engine.mirror import MirrorSource, mirror_pages

    pdf = source if source.suffix.lower() in imageio.PDF_EXTENSIONS else None
    sources = [MirrorSource(r.ocr.words, lambda r=r: (r.display_image, r.dpi or DEFAULT_DPI),
                            r.steps, pdf, r.page_index) for r in results]
    pages = mirror_pages(sources, document)
    copy = MirrorPdf(meta, note=footer_note(template)) if pdf_out else None
    export_mirror_docx(copy.take(pages) if copy else pages, out, meta, template=template)
    if copy and pdf_out:
        copy.save(pdf_out)


def _export_archive(source: Path, results: list[PageResult], document: EditableDocument,
                    out: Path, meta: DocxMetadata, folder: Path) -> None:
    """The archive copy (PDF/A-3b) of what was read, with ``source`` attached."""
    import hashlib

    from app.engine.exporters.archive_pdf import (
        ArchiveSource,
        Attachment,
        archive_pages,
        export_archive_pdf,
    )

    sources = []
    for result in results:
        picture = imageio.save_display(result.display_image,
                                       folder / f"archive-page-{result.page_index + 1:03d}",
                                       result.dpi or DEFAULT_DPI)
        sources.append(ArchiveSource(result.ocr.words, picture, result.dpi or DEFAULT_DPI))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    export_archive_pdf(archive_pages(sources, document), out, meta,
                       attachments=[Attachment(source, source.name, digest)])


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code."""
    from app.engine.exporters.docx_exporter import DocxMetadata, export_docx
    from app.engine.exporters.txt_exporter import export_txt
    from app.engine.ocr.base import EngineUnavailableError, OcrError
    from app.engine.ocr.tesseract_engine import TesseractEngine

    args = _parse_args(argv)
    if not args.input.is_file():
        print(f"error: {args.input} not found", file=sys.stderr)
        return 2
    if args.pdf and not args.mirror:
        print("error: --pdf writes a mirror copy; add --mirror", file=sys.stderr)
        return 2
    options = PipelineOptions(
        languages=args.lang,
        confidence_threshold=args.threshold,
        detect_tables=not args.no_tables,
        detect_figures=not args.no_pictures,
        clean_forms=not args.no_forms,
        preprocess=PreprocessOptions(
            auto_rotate=not args.no_auto_rotate, find_paper=not args.no_find_paper,
            deskew=not args.no_deskew,
            crop_borders=not args.no_crop_borders, denoise=not args.no_denoise,
            contrast=not args.no_contrast, threshold=not args.no_threshold,
        ),
    )
    try:
        engine = TesseractEngine()
        missing = engine.check_languages(args.lang)
        if missing:
            print(f"error: language data not installed: {', '.join(missing)}", file=sys.stderr)
            return 3
        results = process_file(args.input, engine, options, progress=_print_progress)
    except imageio.UnsupportedFileError:
        print(f"error: cannot read {args.input.name} as an image or PDF", file=sys.stderr)
        return 2
    except (EngineUnavailableError, OcrError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3

    out = args.out or args.input.with_suffix(".docx")
    meta = DocxMetadata(title=args.title or args.input.stem, language=args.lang, status="draft",
                        source_note=f"OCR: {engine.version()}, source file {args.input.name}")
    from app.config import resources_dir

    with tempfile.TemporaryDirectory(prefix="archivescan-pictures-") as tmp:
        pictures: dict[tuple[int, int], Picture] = {}
        for result in results:
            pictures.update(save_pictures(result, Path(tmp), "", result.page_index + 1))
        document = build_document(results, args.threshold, pictures)
        template = resources_dir() / "lgu_template.docx"
        if args.mirror:
            _export_mirror(args.input, results, document, out, meta, template, args.pdf)
        else:
            export_docx(document, out, meta, template=template, image_root=Path(tmp))
        if args.pdfa:
            _export_archive(args.input, results, document, args.pdfa, meta, Path(tmp))
    if args.txt:
        export_txt(document, args.txt)
    words = sum(len(r.ocr.words) for r in results)
    weak = sum(r.ocr.weak_words(args.threshold) for r in results)
    mean = float(np.mean([r.ocr.mean_confidence for r in results])) if results else 0.0
    print(f"{out}: {len(results)} page(s), {words} words, mean confidence {mean:.1f}, "
          f"{weak} below {args.threshold:g}, {len(document.pictures())} picture(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
