"""Small pictures of records for slides, search results and the loupe.

One quiet background thread reads them, newest request first, so the window never waits for
a picture and slides scrolled past are skipped. Finished pictures are kept up to a fixed
amount of memory and the oldest are dropped. The thread ends by itself when there is nothing
left to read.

A screen asks for a picture each time it paints: it gets the picture or None, and
:attr:`Previews.ready` says when to paint again.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QObject,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QImage, QImageReader, QPixmap

from app.data.models import Page, Record
from app.engine import imageio, pageops
from app.services.document_service import DocumentService
from app.services.glance_service import GlanceService, Place
from app.ui import clean_sample

log = logging.getLogger(__name__)

SLIDE = QSize(336, 252)       # a slide's picture: the top of the first page
FILE_SIDE = 1500              # longest side of a file's page under the loupe
GLASS_WIDTH = 1240            # a page under the loupe: A4 at 150 DPI, clear to read
STRIP = QSize(520, 92)        # a found word with the words around it
STRIP_SCALE = 0.62            # ... at this share of the scan's own size
MAX_BYTES = 56 * 1024 * 1024  # pictures kept in memory
LARGE = ("glass", "page")     # whole pages for the loupe: the first to go from memory ...
KEEP_LARGE = 3                # ... but for the last few, for going back and forth
NOTHING = 600  # bytes kept for an answer without a picture
MAX_WAITING = 160             # requests kept: more than the slides on a very large screen
IDLE_S = 15.0                 # the thread ends after this long without a request
Key = tuple[str, int, str]    # kind, record id, detail (page number or searched words)


@dataclass
class Glass:
    """A page for the loupe. ``scale``: its pixels for one pixel of the page's own picture."""

    pixmap: QPixmap
    scale: float
    page: int
    pages: int
    to_check: int
    weak: list[QRectF]

    def rect(self, box: tuple[int, int, int, int]) -> QRectF:
        """A word's box on this picture."""
        return QRectF(*(v * self.scale for v in box))


@dataclass
class Found:
    """Where searched words stand in a record, with a strip of the scan around the first."""

    places: list[Place]
    strip: QPixmap | None
    mark: QRectF | None  # the first word's box on the strip


@dataclass
class _Entry:
    stamp: str
    value: object   # QImage or pictures not turned into pixmaps yet, then the finished thing
    finished: bool
    size: int


def to_qimage(array: np.ndarray) -> QImage:
    """A grayscale or RGB array as a QImage with its own memory."""
    array = np.ascontiguousarray(array, dtype=np.uint8)
    height, width = array.shape[:2]
    form = QImage.Format.Format_Grayscale8 if array.ndim == 2 else QImage.Format.Format_RGB888
    stride = width * (1 if array.ndim == 2 else 3)
    return QImage(array.data, width, height, stride, form).copy()


def read_scaled(path: str, width: int) -> QImage:
    """An image file ``width`` pixels wide (never enlarged), decoded at that size when its
    format can. A null image when it cannot be read. The file is open only while it is
    copied into memory: reading a record again must be able to replace it."""
    try:
        data = QByteArray(Path(path).read_bytes())
    except OSError:
        return QImage()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    if size.isValid() and size.width() > width:
        reader.setScaledSize(QSize(width, max(1, round(size.height() * width / size.width()))))
    return reader.read()


def page_image(documents: DocumentService, page: Page, width: int) -> QImage:
    """One page about ``width`` pixels wide: its cleaned picture, or the original file when
    it has not been read yet (turned and cut as someone asked)."""
    if page.display_path and not page.needs_read:
        path = documents.abs_path(page.display_path)
        if path.is_file():
            image = read_scaled(str(path), width)
            if not image.isNull():
                return image
    tall = round(width * 1.6)
    array = imageio.page_preview(documents.abs_path(page.source_file), page.source_page_index,
                                 tall * (2 if page.part else 1))
    if page.changed:
        array = pageops.apply(imageio.PageImage(array, None, page.source_page_index),
                              page.user_rotation, page.part).image
    return to_qimage(array)


def slide_of(image: QImage) -> QImage:
    """The top of a page in a slide's shape, on white when the page is shorter."""
    if image.isNull():
        return image
    image = image.scaledToWidth(SLIDE.width(), Qt.TransformationMode.SmoothTransformation)
    top = image.copy(QRect(0, 0, SLIDE.width(), min(image.height(), SLIDE.height())))
    return top.convertToFormat(QImage.Format.Format_RGB32)


def stamp(record: Record) -> str:
    """Changes whenever the record does, also twice in the same second."""
    return f"{record.version} {record.updated_at}"


def _page_detail(path: Path, index: int, rotation: int, part: str) -> str:
    return f"{index}|{rotation}|{part}|{path}"


class Previews(QObject):
    """Pictures of records, read in the background and kept within :data:`MAX_BYTES`."""

    ready = Signal(str, int)  # kind ("slide", "glass", "find", "file", "page", "sample"), record
    # id (0 for pictures that are not of a record)

    def __init__(self, documents: DocumentService, glances: GlanceService | None = None,
                 parent: QObject | None = None, max_bytes: int = MAX_BYTES) -> None:
        super().__init__(parent)
        self.documents = documents
        self.glances = glances or GlanceService(documents)
        self.max_bytes = max_bytes
        self._kept: OrderedDict[Key, _Entry] = OrderedDict()
        self._bytes = 0
        self._waiting: OrderedDict[Key, str] = OrderedDict()
        self._rounds: dict[str, int] = {}  # files listed again: their pictures are read anew
        self._round = 0
        self._reading: Key | None = None
        self._lock = threading.Condition()
        self._thread: threading.Thread | None = None
        self._closed = False

    # ----------------------------------------------------------------- asking
    def slide(self, record: Record) -> QPixmap | None:
        """The top of the record's first page (None: not there yet, or unreadable)."""
        value = self._get(("slide", record.id, ""), stamp(record))
        return value if isinstance(value, QPixmap) else None

    def glass(self, record: Record, page: int = 0) -> Glass | None:
        """A page of the record for the loupe."""
        value = self._get(("glass", record.id, str(page)), stamp(record))
        return value if isinstance(value, Glass) else None

    def find(self, record: Record, text: str) -> Found | None:
        """Where ``text`` stands in the record."""
        value = self._get(("find", record.id, text), stamp(record))
        return value if isinstance(value, Found) else None

    def file_slide(self, path: Path) -> QPixmap | None:
        """The top of a scan file that is not in the archive yet."""
        value = self._get(("file", 0, str(path)), self._file_stamp(path))
        return value if isinstance(value, QPixmap) else None

    def file_page(self, path: Path, index: int = 0, rotation: int = 0,
                  part: str = "") -> QPixmap | None:
        """A page of a scan file for the loupe, turned and cut as asked."""
        value = self._get(("page", 0, _page_detail(path, index, rotation, part)),
                          self._file_stamp(path))
        return value if isinstance(value, QPixmap) else None

    def sample(self, steps: frozenset[str] | None) -> QPixmap | None:
        """The sample page of the settings: as scanned (None), or after clean-up steps."""
        detail = "scan" if steps is None else ",".join(sorted(steps))
        value = self._get(("sample", 0, detail), "")
        return value if isinstance(value, QPixmap) else None

    def known(self, kind: str, record: Record, detail: str = "") -> bool:
        """True once the request was answered, with a picture or without one."""
        return self._answered((kind, record.id, detail), stamp(record))

    def file_known(self, path: Path) -> bool:
        """True once a file was read for its slide, with a picture or without one."""
        return self._answered(("file", 0, str(path)), self._file_stamp(path))

    def _file_stamp(self, path: Path) -> str:
        return str(self._rounds.get(str(path), 0))

    def _answered(self, key: Key, when: str) -> bool:
        with self._lock:
            entry = self._kept.get(key)
            return entry is not None and entry.stamp == when

    def read_again(self, path: Path) -> None:
        """A file is listed (again): a scanner may have written another page under the same
        name, so a picture kept or being read now is not used."""
        self._round += 1
        self._rounds[str(path)] = self._round

    def forget_files(self) -> None:
        """Let pictures of files go: they are no longer listed."""
        with self._lock:
            for key in [k for k in self._kept if k[0] in ("file", "page")]:
                self._bytes -= self._kept.pop(key).size
            for key in [k for k in self._waiting if k[0] in ("file", "page")]:
                del self._waiting[key]
            self._rounds.clear()

    def bytes_kept(self) -> int:
        """Memory used by the pictures kept."""
        return self._bytes

    def close(self) -> None:
        """Stop reading and let every picture go."""
        with self._lock:
            self._closed = True
            self._waiting.clear()
            self._kept.clear()
            self._bytes = 0
            self._lock.notify_all()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(5.0)

    def _get(self, key: Key, when: str) -> object:
        """What is kept for ``key``. An older picture of the same record is returned while the
        new one is read, so nothing flickers; not of a file, which may hold another page now."""
        with self._lock:
            entry = self._kept.get(key)
            if entry is not None:
                self._kept.move_to_end(key)
            if (entry is None or entry.stamp != when) and not self._closed:
                self._ask(key, when)
        if entry is None or (entry.stamp != when and not key[1]):
            return None
        if not entry.finished:
            entry.value = _finish(entry.value)
            entry.finished = True
        return entry.value

    def _ask(self, key: Key, when: str) -> None:
        if self._reading == key:
            return
        self._waiting[key] = when
        self._waiting.move_to_end(key)
        while len(self._waiting) > MAX_WAITING:
            del self._waiting[next((k for k in self._waiting if k[0] not in LARGE), key)]
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="previews", daemon=True)
            self._thread.start()
        else:
            self._lock.notify_all()

    # ----------------------------------------------------------------- reading (own thread)
    def _run(self) -> None:
        # At normal priority on purpose. Below it, a PC whose processors are all busy reading
        # pauses this thread while it holds Python's lock, and the window waits with it.
        while True:
            with self._lock:
                if not self._waiting and not self._closed:
                    self._lock.wait(IDLE_S)
                if self._closed or not self._waiting:
                    self._thread = None
                    return
                key, when = self._next()
                self._reading = key
            value, size = self._read(key)
            with self._lock:
                self._reading = None
                if self._closed:
                    self._thread = None
                    return
                self._keep(key, _Entry(when, value, False, size))
            try:
                self.ready.emit(key[0], key[1])
            except RuntimeError:  # the window is gone
                return

    def _next(self) -> tuple[Key, str]:
        """The page under the loupe first, then the newest request."""
        for key in reversed(self._waiting):
            if key[0] in ("glass", "page"):
                return key, self._waiting.pop(key)
        return self._waiting.popitem(last=True)

    def _keep(self, key: Key, entry: _Entry) -> None:
        old = self._kept.pop(key, None)
        self._bytes += entry.size - (old.size if old else 0)
        self._kept[key] = entry
        while self._bytes > self.max_bytes and len(self._kept) > 1:
            self._bytes -= self._kept.pop(self._next_to_go()).size

    def _next_to_go(self) -> Key:
        """Old pages for the loupe first: slides in view would be missed."""
        large = [k for k in self._kept if k[0] in LARGE]
        return large[0] if len(large) > KEEP_LARGE else next(iter(self._kept))

    def _read(self, key: Key) -> tuple[object, int]:
        readers: dict[str, Callable[[int, str], tuple[object, int]]] = {
            "slide": self._read_slide, "glass": self._read_glass, "find": self._read_find,
            "file": self._read_file, "page": self._read_page, "sample": self._read_sample}
        try:
            return readers[key[0]](key[1], key[2])
        except Exception as exc:  # a missing or damaged file: the slide says so in words
            log.warning("A preview could not be made (%s)", type(exc).__name__)
            return None, NOTHING

    def _read_slide(self, record_id: int, _detail: str) -> tuple[object, int]:
        pages = self.documents.pages(record_id)
        if not pages:
            return None, NOTHING
        image = slide_of(page_image(self.documents, pages[0], SLIDE.width()))
        return image, image.sizeInBytes()

    def _read_glass(self, record_id: int, detail: str) -> tuple[object, int]:
        glance = self.glances.glance(record_id, int(detail))
        if glance.page is None:
            return None, NOTHING
        image = page_image(self.documents, glance.page, GLASS_WIDTH)
        scale = image.width() / glance.page.width if glance.page.width else 1.0
        # as a pixmap it takes 4 bytes a pixel, whatever it was read as
        return (image, glance, scale, int(detail)), image.width() * image.height() * 4

    @staticmethod
    def _read_file(_record_id: int, detail: str) -> tuple[object, int]:
        image = slide_of(to_qimage(imageio.page_preview(Path(detail), 0, SLIDE.width() * 2)))
        return image, image.sizeInBytes()

    @staticmethod
    def _read_page(_record_id: int, detail: str) -> tuple[object, int]:
        index, rotation, part, path = detail.split("|", 3)
        array = imageio.page_preview(Path(path), int(index), FILE_SIDE)
        page = imageio.PageImage(array, None, int(index))
        image = to_qimage(pageops.apply(page, int(rotation), part).image)
        return image, image.width() * image.height() * 4

    @staticmethod
    def _read_sample(_record_id: int, detail: str) -> tuple[object, int]:
        steps = frozenset(step for step in detail.split(",") if step)
        image = to_qimage(clean_sample.sample_page() if detail == "scan"
                          else clean_sample.cleaned(steps))
        return image, image.width() * image.height() * 4

    def _read_find(self, record_id: int, text: str) -> tuple[object, int]:
        places = self.glances.find(record_id, text)
        if not places:
            return Found([], None, None), NOTHING
        first = places[0]
        page = self.documents.pages(record_id)[first.page]
        full = page.width or 2480
        try:
            image = page_image(self.documents, page, max(1, round(full * STRIP_SCALE)))
        except Exception as exc:  # the scan is missing or damaged: the places are known still
            log.warning("A found word could not be shown (%s)", type(exc).__name__)
            return Found(places, None, None), NOTHING
        scale = image.width() / full
        left, top, width, height = (v * scale for v in first.box)
        x = min(max(0.0, left + width / 2 - STRIP.width() / 2),
                max(0.0, image.width() - STRIP.width()))
        y = min(max(0.0, top + height / 2 - STRIP.height() / 2),
                max(0.0, image.height() - STRIP.height()))
        strip = image.copy(QRect(round(x), round(y), min(STRIP.width(), image.width()),
                                 min(STRIP.height(), image.height())))
        strip = strip.convertToFormat(QImage.Format.Format_RGB32)
        mark = QRectF(left - round(x), top - round(y), width, height)
        return (places, strip, mark), strip.sizeInBytes()


def _finish(value: object) -> object:
    """Turn what the thread read into pixmaps (window thread only)."""
    if isinstance(value, QImage):
        return QPixmap.fromImage(value) if not value.isNull() else None
    if isinstance(value, tuple) and len(value) == 4:
        image, glance, scale, page = value
        if image.isNull():
            return None
        weak = [QRectF(*(v * scale for v in box)) for box in glance.weak]
        return Glass(QPixmap.fromImage(image), scale, page, glance.pages, glance.to_check, weak)
    if isinstance(value, tuple):
        places, strip, mark = value
        return Found(places, QPixmap.fromImage(strip), mark)
    return value
