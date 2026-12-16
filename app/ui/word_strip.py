"""The words still to check on the page shown, cut from the scan and laid side by side."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.ui.theme import (
    CONTROL_EDGE_HOVER,
    GLASS,
    GLASS_PALE,
    INK,
    LIT_LINE,
    MUTED,
    PAPER,
    semibold,
)

CARD = 156       # width of one word's card
GAP = 10
CROP = 40        # height of the piece of scan on it
LETTER = 21.0    # a word's height on the card, whatever its size on the paper
FADE = 34        # the strip fades out where more words follow


@dataclass(frozen=True)
class StripWord:
    """One word: its number on the page, its place on the scan, and its text now."""

    index: int
    box: QRectF
    text: str


class WordStrip(QWidget):
    """Cards of the words to check. A click chooses one; the wheel moves along them. Only the
    cards in view are drawn, straight from the page picture, so no copies are kept."""

    picked = Signal(int)  # the word's number on the page

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.words: list[StripWord] = []
        self.message = ""
        self._page: QPixmap | None = None
        self._chosen: int | None = None
        self._under: int | None = None
        self._shift = 0.0
        self.setMouseTracking(True)
        self.setAccessibleName(self.tr("Words to check on this page"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        """A few cards; the strip takes whatever width is left."""
        return QSize(3 * CARD, CROP + self.fontMetrics().height() + 22)

    def minimumSizeHint(self) -> QSize:
        """At least one card."""
        return QSize(CARD, self.sizeHint().height())

    # ----------------------------------------------------------------- content
    def set_words(self, page: QPixmap | None, words: list[StripWord], message: str = "") -> None:
        """Show these words of ``page``; with none, ``message``."""
        moved = [w.index for w in words] != [w.index for w in self.words]
        self._page, self.words, self.message = page, list(words), message
        if moved:
            self._under = None
            self._scroll_to(self._shift)
        self.update()

    def choose(self, index: int | None) -> None:
        """Show which word is being checked, and bring its card into view."""
        self._chosen = index
        at = next((n for n, w in enumerate(self.words) if w.index == index), None)
        if at is not None:
            left = at * (CARD + GAP)
            lead = min(CARD * 0.5, max(0.0, (self.width() - CARD) / 2))
            if left - lead < self._shift:
                self._scroll_to(left - lead)
            elif left + CARD + lead > self._shift + self.width():
                self._scroll_to(left + CARD + lead - self.width())
        self.update()

    def _scroll_to(self, shift: float) -> None:
        most = len(self.words) * (CARD + GAP) - GAP + 4 - self.width()
        self._shift = min(max(0.0, shift), max(0.0, most))
        self.update()

    def card_rect(self, n: int) -> QRectF:
        """Card ``n`` on the widget."""
        return QRectF(2 + n * (CARD + GAP) - self._shift, 2, CARD, self.height() - 4)

    def _card_at(self, point: QPointF) -> int | None:
        return next((n for n in range(len(self.words)) if self.card_rect(n).contains(point)),
                    None)

    # ----------------------------------------------------------------- pointer
    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Choose the word under the pointer."""
        n = self._card_at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and n is not None:
            self.picked.emit(self.words[n].index)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Light up the card under the pointer."""
        n = self._card_at(event.position())
        if n != self._under:
            self._under = n
            self.setCursor(Qt.CursorShape.PointingHandCursor if n is not None
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, event: QEvent) -> None:
        """No card under the pointer."""
        super().leaveEvent(event)
        self._under = None
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Move along the words."""
        turn = event.angleDelta()
        self._scroll_to(self._shift - (turn.y() or turn.x()))
        event.accept()

    def resizeEvent(self, event) -> None:
        """Leave no gap at the right when the window grows."""
        super().resizeEvent(event)
        self._scroll_to(self._shift)

    # ----------------------------------------------------------------- drawing
    def paintEvent(self, _event: QPaintEvent) -> None:
        """The cards in view, fading where more follow."""
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform)
        if not self.words:
            painter.setPen(QColor(MUTED))
            painter.drawText(QRectF(self.rect()), int(Qt.AlignmentFlag.AlignVCenter
                                                      | Qt.TextFlag.TextWordWrap), self.message)
            painter.end()
            return
        first = max(0, int(self._shift // (CARD + GAP)))
        for n in range(first, len(self.words)):
            card = self.card_rect(n)
            if card.left() > self.width():
                break
            self._paint_card(painter, card, self.words[n], n == self._under)
        ends = len(self.words) * (CARD + GAP) - GAP - self._shift
        for there, x, outer in ((self._shift > 1, 0, 0.0),
                                (ends > self.width() + 1, self.width() - FADE, 1.0)):
            if there:
                fade = QLinearGradient(x, 0, x + FADE, 0)
                clear = QColor(PAPER)
                clear.setAlpha(0)
                fade.setColorAt(outer, QColor(PAPER))
                fade.setColorAt(1 - outer, clear)
                painter.fillRect(QRectF(x, 0, FADE, self.height()), fade)
        painter.end()

    def _paint_card(self, painter: QPainter, card: QRectF, word: StripWord, under: bool) -> None:
        chosen = word.index == self._chosen
        edge = GLASS if chosen else CONTROL_EDGE_HOVER if under else LIT_LINE
        painter.setPen(QPen(QColor(edge), 2 if chosen else 1))
        painter.setBrush(QColor(GLASS if chosen else GLASS_PALE if under else "#F3F7F9"))
        painter.drawRoundedRect(card, 8, 8)
        crop = QRectF(card.left() + 5, card.top() + 5, card.width() - 10, CROP)
        painter.fillRect(crop, QColor(PAPER))
        if self._page is not None and word.box.height() > 0:
            scale = min(1.6, LETTER / word.box.height())
            if word.box.width() * scale > crop.width() - 12:  # a long word still fits whole
                scale = (crop.width() - 12) / word.box.width()
            middle = word.box.center()
            painter.save()
            painter.setClipRect(crop)
            part = QRectF(middle.x() - crop.width() / 2 / scale,
                          middle.y() - crop.height() / 2 / scale,
                          crop.width() / scale, crop.height() / scale)
            painter.translate(crop.center())
            painter.scale(scale, scale)
            painter.translate(-middle)
            seen = part.intersected(QRectF(self._page.rect()))
            painter.drawPixmap(seen, self._page, seen)
            painter.restore()
        font = semibold(self.font())
        painter.setFont(font)
        painter.setPen(QColor(PAPER if chosen else INK))
        metrics = QFontMetrics(font)
        painter.drawText(QRectF(crop.left(), crop.bottom() + 1, crop.width(),
                                card.bottom() - crop.bottom() - 1),
                         int(Qt.AlignmentFlag.AlignCenter),
                         metrics.elidedText(word.text, Qt.TextElideMode.ElideRight,
                                            round(crop.width())))
