"""Scan viewer: zoom/pan the page image, show weak-word boxes, click a word to select it."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QWidget,
)

from app.engine.ocr.base import OcrWord
from app.ui.theme import DESK, HIGHLIGHT, MUTED

ZOOM_STEP = 1.25
MIN_SCALE = 0.05
MAX_SCALE = 8.0
CLICK_SLOP = 4  # pixels the mouse may move and still count as a click


class ScanView(QGraphicsView):
    """Shows one processed page with its OCR word boxes."""

    word_clicked = Signal(int)  # word index on the current page

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor(DESK))
        self._pixmap: QGraphicsPixmapItem | None = None
        self._words: list[OcrWord] = []
        self._highlight: QGraphicsRectItem | None = None
        self._press: QPoint | None = None
        self._fit = True

    # ----------------------------------------------------------------- content
    def clear_page(self, message: str = "") -> None:
        """Remove the image (optionally showing a short message instead)."""
        self.scene().clear()
        self._pixmap = None
        self._words = []
        self._highlight = None
        if message:
            item = self.scene().addText(message)
            item.setDefaultTextColor(QColor(MUTED))
        self.resetTransform()

    def set_page(self, image_path: Path | None, words: list[OcrWord],
                 weak: set[int] | None = None) -> bool:
        """Show a page image and mark the ``weak`` word indexes. Returns False if unreadable."""
        pixmap = QPixmap(str(image_path)) if image_path and image_path.is_file() else QPixmap()
        return self._show(pixmap, words, weak)

    def set_picture(self, rgb: np.ndarray, words: list[OcrWord],
                    weak: set[int] | None = None) -> bool:
        """Like :meth:`set_page`, for a picture held in memory (RGB, ``words`` in its
        pixels)."""
        rgb = np.ascontiguousarray(rgb[:, :, :3], dtype=np.uint8)
        height, width = rgb.shape[:2]
        image = QImage(rgb.data, width, height, 3 * width, QImage.Format.Format_RGB888)
        return self._show(QPixmap.fromImage(image.copy()), words, weak)

    def _show(self, pixmap: QPixmap, words: list[OcrWord], weak: set[int] | None) -> bool:
        if pixmap.isNull():
            self.clear_page(self.tr("The scan image is not available."))
            return False
        self.scene().clear()
        self._highlight = None
        self._words = list(words)
        self._pixmap = self.scene().addPixmap(pixmap)
        self._pixmap.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().setSceneRect(QRectF(pixmap.rect()))
        weak_brush = QBrush(QColor(217, 160, 33, 80))  # needs-review amber, see-through
        for n, word in enumerate(self._words):
            if weak and n in weak:
                box = self.scene().addRect(QRectF(word.left, word.top, word.width, word.height),
                                           QPen(Qt.PenStyle.NoPen), weak_brush)
                box.setZValue(1)
        self.fit_to_window()
        return True

    def highlight_word(self, index: int) -> None:
        """Draw a box around word ``index`` and scroll it into view."""
        if self._highlight is not None:
            self.scene().removeItem(self._highlight)
            self._highlight = None
        if not 0 <= index < len(self._words):
            return
        word = self._words[index]
        pen = QPen(QColor(HIGHLIGHT), 3)
        pen.setCosmetic(True)
        rect = QRectF(word.left - 3, word.top - 3, word.width + 6, word.height + 6)
        self._highlight = self.scene().addRect(rect, pen)
        self._highlight.setZValue(2)
        self.ensureVisible(rect, 80, 80)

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

    def actual_size(self) -> None:
        """One image pixel per screen pixel."""
        self._fit = False
        self.resetTransform()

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
        if self._fit:
            self.fit_to_window()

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
