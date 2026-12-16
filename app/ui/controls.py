"""Small controls the standard set lacks: a segmented choice, a switch, status marks, and the
tile that counts down the trial days."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from app.data.models import FINAL_STATUSES, RecordStatus
from app.ui.messages import STATUS_COLORS
from app.ui.theme import (
    CONTROL_EDGE,
    GLASS,
    HOVER,
    INK,
    NOTE_INK,
    PAPER,
    PLUM,
    RAIL_LINE,
    WARN_INK,
    semibold,
)


def paint_status_mark(painter: QPainter, centre: QPointF, status: RecordStatus | str) -> None:
    """The small mark before a status in words: a ring while work is open, a filled square
    once the record is approved. Never shown without the words."""
    status = RecordStatus(status)
    colour = QColor(STATUS_COLORS[status])
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if status in FINAL_STATUSES:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(QRectF(centre.x() - 5, centre.y() - 5, 10, 10), 2, 2)
    else:
        painter.setPen(QPen(colour, 2.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(centre, 4.2, 4.2)
    painter.restore()


class Segments(QFrame):
    """One choice out of a few, shown side by side (arrow keys move between them)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("segments")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for key, label in options:
            button = QPushButton(label)
            button.setObjectName("segment")
            button.setCheckable(True)
            self._group.addButton(button)
            self.buttons[key] = button
            row.addWidget(button)
        next(iter(self.buttons.values())).setChecked(True)
        self._group.buttonClicked.connect(lambda _button: self.changed.emit(self.current()))

    def current(self) -> str:
        """Key of the chosen option."""
        return next(key for key, button in self.buttons.items() if button.isChecked())

    def choose(self, key: str) -> None:
        """Choose an option without saying so through :attr:`changed`."""
        self.buttons[key].setChecked(True)


class Switch(QCheckBox):
    """An on/off switch; behaves as a tick box (Space turns it on and off)."""

    TRACK = QSize(38, 22)

    def sizeHint(self) -> QSize:
        """Track, gap and label."""
        width = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(self.TRACK.width() + (8 + width if self.text() else 0) + 6,
                     max(self.TRACK.height(), self.fontMetrics().height()) + 6)

    def minimumSizeHint(self) -> QSize:
        """Never cut the label."""
        return self.sizeHint()

    def hitButton(self, pos) -> bool:
        """The whole widget switches, label included."""
        return self.rect().contains(pos)

    def paintEvent(self, _event: QPaintEvent) -> None:
        """Track, knob, label and the focus ring."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(3, (self.height() - self.TRACK.height()) / 2, self.TRACK.width(),
                       self.TRACK.height())
        on = self.isChecked()
        colour = QColor(GLASS if on else CONTROL_EDGE)
        if not self.isEnabled():
            colour = QColor(RAIL_LINE)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(track, 11, 11)
        x = track.right() - 11 if on else track.left() + 11
        painter.setBrush(QColor(PAPER))
        painter.drawEllipse(QPointF(x, track.center().y()), 8, 8)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(INK), 1.5))
            painter.drawRoundedRect(track.adjusted(-2.5, -2.5, 2.5, 2.5), 13, 13)
        painter.setPen(QColor(INK))
        painter.drawText(QRectF(track.right() + 8, 0, self.width(), self.height()),
                         int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                         self.text())
        painter.end()


class DaysTile(QPushButton):
    """Days left of the trial (or of the days after a licence ended) as a ring that empties.
    The number and words are always shown; click it for the licence window."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.days, self.total = 0, 1
        self.caption = ""
        self.warning = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("border: none; background: transparent; padding: 0;")

    def sizeHint(self) -> QSize:
        """Ring and two short lines."""
        return QSize(92, 66 + 2 * self.fontMetrics().height())

    def minimumSizeHint(self) -> QSize:
        """Never cut: on a low screen the list of screens above it scrolls instead."""
        return self.sizeHint()

    def show_days(self, days: int, total: int, caption: str, warning: bool = False) -> None:
        """Set the count, what it counts down from, and the words under it."""
        self.days, self.total, self.caption = days, max(1, total), caption
        self.warning = warning
        self.setAccessibleName(f"{days} {caption}")
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        """The ring, the number in it and the caption."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse() or self.hasFocus():
            painter.setPen(QPen(QColor(GLASS), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
            painter.setBrush(QColor(HOVER))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(6, 2, -6, -2), 10, 10)
        ring = QRectF(self.width() / 2 - 22, 9, 44, 44)
        colour = QColor(NOTE_INK if self.days <= 0 else WARN_INK if self.warning else PLUM)
        painter.setPen(QPen(QColor(RAIL_LINE), 5))
        painter.setBrush(QColor(PAPER))
        painter.drawEllipse(ring)
        share = min(1.0, max(0.0, self.days / self.total))
        if share:
            pen = QPen(colour, 5)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawArc(ring, 90 * 16, -round(share * 360 * 16))
        painter.setPen(QColor(INK))
        painter.setFont(semibold(self.font(), 1.25))
        painter.drawText(ring, int(Qt.AlignmentFlag.AlignCenter), str(self.days))
        small = QFont(self.font())
        small.setPointSizeF(max(8.5, small.pointSizeF() * 0.9))
        painter.setFont(small)
        painter.setPen(colour)
        painter.drawText(QRectF(4, ring.bottom() + 5, self.width() - 8,
                                self.height() - ring.bottom() - 5),
                         int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                             | Qt.TextFlag.TextWordWrap), self.caption)
        painter.end()


class DaysDial(QWidget):
    """The trial or licence under a glass: the days left, large, inside a ring that empties."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.days, self.total = 0, 1
        self.caption = ""
        self.warning = False
        self.setFixedSize(212, 212)

    def show_days(self, days: int, total: int, caption: str, warning: bool = False) -> None:
        """Set the count, what it counts down from and the words under the number."""
        self.days, self.total, self.caption = days, max(1, total), caption
        self.warning = warning
        self.setAccessibleName(f"{days} {caption}")
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        """Glass, ring, number, words."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        glass = QRectF(self.rect()).adjusted(14, 14, -14, -14)
        painter.setPen(QPen(QColor(CONTROL_EDGE), 1))
        painter.setBrush(QColor(HOVER))
        painter.drawEllipse(glass.adjusted(-11, -11, 11, 11))
        painter.setBrush(QColor(PAPER))
        painter.setPen(QPen(QColor(RAIL_LINE), 11))
        painter.drawEllipse(glass)
        colour = QColor(NOTE_INK if self.days <= 0 else WARN_INK if self.warning else PLUM)
        share = min(1.0, max(0.0, self.days / self.total))
        if share:
            pen = QPen(colour, 11)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(glass, 90 * 16, -round(share * 360 * 16))
        big = semibold(self.font(), 4.2)
        painter.setFont(big)
        painter.setPen(QColor(INK))
        number = QRectF(glass.left(), glass.center().y() - 52, glass.width(), 68)
        painter.drawText(number, int(Qt.AlignmentFlag.AlignCenter), str(self.days))
        painter.setFont(semibold(self.font()))
        painter.setPen(colour)
        painter.drawText(QRectF(glass.left() + 22, number.bottom(), glass.width() - 44, 44),
                         int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                             | Qt.TextFlag.TextWordWrap), self.caption)
        painter.end()
