"""Scan viewer: zoom/pan the page image, show weak-word boxes, click a word to select it.

With the loupe on, a round glass lies over the page: it follows the pointer, and rests on the
word being checked when the pointer is elsewhere."""

from __future__ import annotations

from collections.abc import Set
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QStyleOptionGraphicsItem,
    QWidget,
)

from app.engine.ocr.base import OcrWord
from app.ui import motion
from app.ui.loupe import WEAK_WASH, Loupe
from app.ui.theme import HIGHLIGHT, MUTED

ZOOM_STEP = 1.25
MIN_SCALE = 0.05
MAX_SCALE = 8.0
CLICK_SLOP = 4  # pixels the mouse may move and still count as a click
LENS = 2.5                    # the loupe enlarges the page this many times ...
LENS_LEAST, LENS_MOST = 0.5, 2.0  # ... but stays between these shares of the scan's size


class PageItem(QGraphicsPixmapItem):
    """The page picture. Shown small, it is drawn from a copy reduced once with every pixel
    counted: sharper than skipping pixels, and quicker each time part of it is redrawn."""

    def __init__(self, pixmap: QPixmap) -> None:
        super().__init__(pixmap)
        self.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemUsesExtendedStyleOption)
        self._reduced: dict[int, QPixmap] = {}

    def _level(self, share: int) -> QPixmap:
        if share not in self._reduced:
            self._reduced.clear()  # one copy at a time: zooming makes another when needed
            full = self.pixmap()
            self._reduced[share] = full.scaledToWidth(
                max(1, full.width() // share), Qt.TransformationMode.SmoothTransformation)
        return self._reduced[share]

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem,
              widget: QWidget | None = None) -> None:
        """Only the part that changed, from the copy nearest in size."""
        scale = option.levelOfDetailFromTransform(painter.worldTransform())
        share = 1 if scale > 0.55 else 2 if scale > 0.28 else 4
        if share == 1:
            super().paint(painter, option, widget)
            return
        small = self._level(share)
        across = small.width() / max(1, self.pixmap().width())
        down = small.height() / max(1, self.pixmap().height())
        part = option.exposedRect.intersected(self.boundingRect())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(part, small, QRectF(part.x() * across, part.y() * down,
                                               part.width() * across, part.height() * down))


class ScanView(QGraphicsView):
    """Shows one processed page with its OCR word boxes."""

    word_clicked = Signal(int)  # word index on the current page

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scan")
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self._pixmap: QGraphicsPixmapItem | None = None
        self._words: list[OcrWord] = []
        self._weak: set[int] = set()
        self._weak_boxes: list[QGraphicsRectItem] = []
        self._highlight: QGraphicsRectItem | None = None
        self._marked: int | None = None  # index of the word outlined
        self._press: QPoint | None = None
        self._fit = True
        self._loupe: Loupe | None = None
        self._rest: QPointF | None = None  # where the loupe lies when the pointer is away
        self._seen = QPointF()             # the place under the loupe now
        self._glide = QVariantAnimation(self)
        self._glide.setDuration(motion.GLIDE_MS)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._glide.valueChanged.connect(self._place_loupe)
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.valueChanged.connect(self._page_moved)

    # ----------------------------------------------------------------- content
    def clear_page(self, message: str = "") -> None:
        """Remove the image (optionally showing a short message instead)."""
        self._forget()
        if message:
            item = self.scene().addText(message)
            item.setDefaultTextColor(QColor(MUTED))
            self.scene().setSceneRect(item.boundingRect())
        self.resetTransform()

    def _forget(self) -> None:
        self._glide.stop()
        self.scene().clear()
        self._pixmap = None
        self._words, self._weak, self._weak_boxes = [], set(), []
        self._highlight = self._marked = self._rest = None
        if self._loupe is not None:
            self._loupe.set_picture(None)
            self._loupe.hide()

    def set_page(self, image_path: Path | None, words: list[OcrWord],
                 weak: Set[int] | None = None) -> bool:
        """Show a page image and mark the ``weak`` word indexes. Returns False if unreadable."""
        pixmap = QPixmap(str(image_path)) if image_path and image_path.is_file() else QPixmap()
        return self._show(pixmap, words, weak)

    def set_picture(self, rgb: np.ndarray, words: list[OcrWord],
                    weak: Set[int] | None = None) -> bool:
        """Like :meth:`set_page`, for a picture held in memory (RGB, ``words`` in its
        pixels)."""
        rgb = np.ascontiguousarray(rgb[:, :, :3], dtype=np.uint8)
        height, width = rgb.shape[:2]
        image = QImage(rgb.data, width, height, 3 * width, QImage.Format.Format_RGB888)
        return self._show(QPixmap.fromImage(image), words, weak)  # copied while ``rgb`` lives

    def _show(self, pixmap: QPixmap, words: list[OcrWord], weak: Set[int] | None) -> bool:
        if pixmap.isNull():
            self.clear_page(self.tr("The scan image is not available."))
            return False
        self._forget()
        self._words = list(words)
        self._pixmap = PageItem(pixmap)
        self.scene().addItem(self._pixmap)
        edge = QPen(QColor("#9AAAB3"), 1)
        edge.setCosmetic(True)
        self.scene().addRect(QRectF(pixmap.rect()), edge)
        self.scene().setSceneRect(QRectF(pixmap.rect()))
        if self._loupe is not None:
            self._loupe.set_picture(pixmap)
        self.mark_weak(weak or set())
        self.fit_to_window()
        return True

    def page_pixmap(self) -> QPixmap | None:
        """The page picture shown (None: no page)."""
        return self._pixmap.pixmap() if self._pixmap is not None else None

    def mark_weak(self, weak: Set[int]) -> None:
        """Wash the words still to check in amber (the page itself stays as it is)."""
        weak = {n for n in weak if 0 <= n < len(self._words)}
        if weak == self._weak and len(self._weak_boxes) == len(weak):
            return
        for box in self._weak_boxes:
            self.scene().removeItem(box)
        self._weak = set(weak)
        self._weak_boxes = []
        for n in sorted(weak):
            box = self.scene().addRect(_rect(self._words[n]), QPen(Qt.PenStyle.NoPen),
                                       QBrush(WEAK_WASH))
            box.setZValue(1)
            self._weak_boxes.append(box)
        self._mark_loupe()

    def highlight_word(self, index: int, glide: bool = False) -> None:
        """Draw a box around word ``index``, scroll it into view and lay the loupe on it."""
        if self._highlight is not None:
            self.scene().removeItem(self._highlight)
            self._highlight = self._marked = None
        if not 0 <= index < len(self._words):
            self._mark_loupe()
            return
        pen = QPen(QColor(HIGHLIGHT), 3)
        pen.setCosmetic(True)
        rect = _rect(self._words[index]).adjusted(-3, -3, 3, 3)
        self._highlight = self.scene().addRect(rect, pen)
        self._highlight.setZValue(2)
        self._marked = index
        self._mark_loupe()
        self.ensureVisible(rect, 80, 80)
        self.rest_on(index, glide)

    # ----------------------------------------------------------------- the loupe
    def show_loupe(self, shown: bool) -> None:
        """Lay the loupe on the page, or put it away."""
        if not shown:
            self._glide.stop()
            if self._loupe is not None:
                self._loupe.setParent(None)
                self._loupe.deleteLater()
                self._loupe = None
            return
        if self._loupe is None:
            self._loupe = Loupe(self._loupe_size(), self, rim=9)
            self._loupe.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._loupe.hide()
            self.viewport().setMouseTracking(True)
            if self._pixmap is not None:
                self._loupe.set_picture(self._pixmap.pixmap())
                self._mark_loupe()
                self._back_to_rest()

    def rest_on(self, index: int, glide: bool = False) -> None:
        """Lay the loupe on word ``index`` until the pointer takes it along."""
        if not 0 <= index < len(self._words):
            return
        start, self._rest = self._seen, _rect(self._words[index]).center()
        self._glide.stop()
        if self._loupe is None:
            return
        if glide and self._loupe.isVisible() and motion.allowed():
            self._glide.setStartValue(start)
            self._glide.setEndValue(self._rest)
            self._glide.start()
        else:
            self._place_loupe(self._rest)

    def _loupe_size(self) -> int:
        return min(260, max(150, round(min(self.width() * 0.5, self.height() * 0.52))))

    def _mark_loupe(self) -> None:
        if self._loupe is not None and self._loupe.picture() is not None:
            mark = _rect(self._words[self._marked]) if self._marked is not None else None
            self._loupe.set_marks([_rect(self._words[n]) for n in sorted(self._weak)], mark)

    def _place_loupe(self, point: QPointF) -> None:
        """The loupe over a place on the page, kept inside the view."""
        loupe = self._loupe
        if loupe is None or self._pixmap is None:
            return
        self._seen = QPointF(point)
        loupe.zoom = min(LENS_MOST, max(LENS_LEAST, self.current_scale() * LENS))
        loupe.look_at(point.x(), point.y())
        at = self.mapFromScene(point) - QPoint(loupe.width() // 2, loupe.height() // 2)
        space = self.viewport().rect()
        loupe.move(min(max(at.x(), 0), max(0, space.width() - loupe.width())),
                   min(max(at.y(), 0), max(0, space.height() - loupe.height())))
        if not loupe.isVisible():
            loupe.show()
            loupe.raise_()

    def _back_to_rest(self) -> None:
        if self._loupe is None:
            return
        if self._rest is None:
            self._loupe.hide()
        else:
            self._place_loupe(self._rest)

    def _page_moved(self) -> None:
        """Scrolled or zoomed: the loupe stays on its place of the page."""
        if self._loupe is not None and self._loupe.isVisible():
            self._place_loupe(self._seen)

    def word_at(self, x: float, y: float) -> int | None:
        """Index of the smallest word box containing the scene point, if any."""
        best: tuple[float, int] | None = None
        for n, word in enumerate(self._words):
            if (word.left - 2 <= x <= word.right + 2) and (word.top - 2 <= y <= word.bottom + 2):
                area = float(word.width * word.height)
                if best is None or area < best[0]:
                    best = (area, n)
        return best[1] if best else None

    # ----------------------------------------------------------------- zoom
    def current_scale(self) -> float:
        """Horizontal scale factor of the view."""
        return self.transform().m11()

    def _zoom(self, factor: float) -> None:
        target = self.current_scale() * factor
        if MIN_SCALE <= target <= MAX_SCALE:
            self._fit = False
            self.scale(factor, factor)
            self._page_moved()

    def zoom_in(self) -> None:
        """Enlarge."""
        self._zoom(ZOOM_STEP)

    def zoom_out(self) -> None:
        """Shrink."""
        self._zoom(1 / ZOOM_STEP)

    def fit_to_window(self) -> None:
        """Show the whole page."""
        self._fit = True
        if self._pixmap is not None:
            self.fitInView(self._pixmap, Qt.AspectRatioMode.KeepAspectRatio)
            self._page_moved()

    def actual_size(self) -> None:
        """One image pixel per screen pixel."""
        self._fit = False
        self.resetTransform()
        self._page_moved()

    # ----------------------------------------------------------------- events
    def wheelEvent(self, event: QWheelEvent) -> None:
        """Ctrl + wheel zooms; the plain wheel scrolls."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_in() if event.angleDelta().y() > 0 else self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    def resizeEvent(self, event) -> None:
        """Keep the page fitted while the window is resized, unless the user zoomed."""
        super().resizeEvent(event)
        if self._loupe is not None:
            size = self._loupe_size()
            self._loupe.setFixedSize(size, size)
        if self._fit:
            self.fit_to_window()
        else:
            self._page_moved()

    def mouseMoveEvent(self, event) -> None:
        """The loupe follows the pointer over the page (dragging moves the page)."""
        super().mouseMoveEvent(event)
        if self._loupe is None or self._pixmap is None \
                or event.buttons() != Qt.MouseButton.NoButton:
            return
        point = self.mapToScene(event.position().toPoint())
        if self._pixmap.boundingRect().contains(point):
            self._glide.stop()
            self._place_loupe(point)
        else:
            self._back_to_rest()

    def leaveEvent(self, event) -> None:
        """The pointer left: the loupe goes back to the word being checked."""
        super().leaveEvent(event)
        self._back_to_rest()

    def mousePressEvent(self, event) -> None:
        """Remember where a possible click started."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        """A click (not a drag) on a word selects it."""
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        moved = (event.position().toPoint() - self._press).manhattanLength()
        self._press = None
        if moved > CLICK_SLOP:
            return
        point = self.mapToScene(event.position().toPoint())
        index = self.word_at(point.x(), point.y())
        if index is not None:
            self.highlight_word(index)
            self.word_clicked.emit(index)


def _rect(word: OcrWord) -> QRectF:
    return QRectF(word.left, word.top, word.width, word.height)
