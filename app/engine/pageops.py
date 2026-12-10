"""Page tools: a page turned or split by a person, and the text that goes with each page.

The original file is never changed. A person's choices (``rotation``: clockwise degrees;
``part``: one half of a two-page spread) are applied to a copy of the page each time it is
read. The page is turned first, then split, so a spread scanned sideways is turned upright
before it is cut in two.

The record's text keeps one stretch of blocks per page, between page breaks. When pages
are moved or taken out, their stretches move with them; a page that must be read again
gets an empty stretch until it is.
"""

from __future__ import annotations

import dataclasses

import cv2
import numpy as np

from app.engine.document import Block, EditableDocument
from app.engine.geometry import PageSetup
from app.engine.imageio import PageImage
from app.engine.preprocess import rotate_right_angle, to_gray

ROTATIONS = (0, 90, 180, 270)
PARTS = ("", "left", "right")
GUTTER_BAND = 0.12   # the fold is looked for this far either side of the middle
GUTTER_SMOOTH = 0.01  # columns averaged over this share of the width


def gutter(image: np.ndarray) -> int:
    """The column where a two-page spread folds: the one nearest the middle with the least
    going on from top to bottom. A fold is plain (a light gap between two pages of print)
    or evenly dark (the shadow of a bound book's spine); columns of print are neither."""
    gray = to_gray(image)
    height, width = gray.shape
    if width < 20:
        return width // 2
    rows = gray[int(height * 0.05):max(int(height * 0.95), int(height * 0.05) + 1)]
    busy = rows.astype(np.float32).std(axis=0)
    window = max(3, int(width * GUTTER_SMOOTH)) | 1
    busy = cv2.blur(busy.reshape(1, -1), (window, 1)).ravel()
    low, high = int(width * (0.5 - GUTTER_BAND)), int(width * (0.5 + GUTTER_BAND))
    band = busy[low:high + 1]
    middle = width / 2
    # a little preference for the middle settles ties the same way every time
    penalty = np.abs(np.arange(low, high + 1) - middle) / width * (band.max() - band.min() + 1)
    return low + int(np.argmin(band + 0.1 * penalty))


def apply(page: PageImage, rotation: int | None, part: str) -> PageImage:
    """The page as a person set it: turned by ``rotation`` (None: as it is), then halved.

    A PDF page's own words no longer fit a turned or cut page: they are dropped, and the
    page is read like a scan.
    """
    if (rotation or 0) % 360 == 0 and not part:
        return page
    image = rotate_right_angle(page.image, rotation or 0)
    if part:
        cut = gutter(image)
        image = image[:, :cut] if part == "left" else image[:, cut:]
    return dataclasses.replace(page, image=np.ascontiguousarray(image), words=None)


def thumbnail(page: PageImage, rotation: int | None, part: str, size: int = 220) -> np.ndarray:
    """A small RGB picture of the page as it will be read."""
    image = page.image
    scale = size * 2 / max(image.shape[:2])  # cut and turned at twice the size, then shrunk
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    shown = apply(dataclasses.replace(page, image=image, words=None), rotation, part).image
    scale = size / max(shown.shape[:2])
    if scale < 1:
        shown = cv2.resize(shown, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    if shown.ndim == 2:
        shown = cv2.cvtColor(shown, cv2.COLOR_GRAY2RGB)
    return np.ascontiguousarray(shown[:, :, :3])


# --------------------------------------------------------------------------- text by page
def page_texts(document: EditableDocument) -> list[list[Block]]:
    """The document's blocks page by page (split at page breaks)."""
    pages: list[list[Block]] = [[]]
    for block in document.blocks:
        if block.kind == "page_break":
            pages.append([])
        else:
            pages[-1].append(block)
    return pages


def _moved_ref(ref: str | None, index: int) -> str | None:
    if not ref or ":" not in ref:
        return ref
    _, word = ref.split(":", 1)
    return f"{index}:{word}"


def renumber(blocks: list[Block], index: int) -> list[Block]:
    """Copies of one page's blocks, now the page at ``index``."""
    out = []
    for block in blocks:
        runs = [dataclasses.replace(run, ref=_moved_ref(run.ref, index)) for run in block.runs]
        cells = [[[_moved_ref(ref, index) or "" for ref in cell] for cell in row]
                 for row in block.cell_refs]
        out.append(dataclasses.replace(block, runs=runs, page=index, cell_refs=cells))
    return out


def join_pages(pages: list[list[Block]],
               setups: list[PageSetup | None]) -> EditableDocument:
    """One document from each page's blocks (already numbered) and page setup."""
    blocks: list[Block] = []
    for index, page in enumerate(pages):
        if index:
            blocks.append(Block(kind="page_break", page=index))
        blocks.extend(page)
    return EditableDocument(blocks=blocks, page_setups=list(setups))


def setups_of(document: EditableDocument, count: int) -> list[PageSetup | None]:
    """The document's page setups, one per page (None where unknown)."""
    setups = list(document.page_setups[:count])
    return setups + [None] * (count - len(setups))
