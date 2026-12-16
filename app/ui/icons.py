"""Line icons for the screen list, drawn by the painter (no image files, sharp at any size)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

UNITS = 24  # the drawing grid


def _lines(path: QPainterPath, *points: tuple[float, float]) -> None:
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)


def _circle(path: QPainterPath, x: float, y: float, radius: float) -> None:
    path.addEllipse(QPointF(x, y), radius, radius)


def _import(path: QPainterPath) -> None:
    _lines(path, (12, 4), (12, 14))
    _lines(path, (8, 10), (12, 14), (16, 10))
    _lines(path, (4.5, 15), (4.5, 19.5), (19.5, 19.5), (19.5, 15))


def _queue(path: QPainterPath) -> None:
    for y in (6.5, 12, 17.5):
        _lines(path, (9.5, y), (20, y))
        _circle(path, 5, y, 0.6)


def _search(path: QPainterPath) -> None:
    _circle(path, 10.5, 10.5, 6)
    _lines(path, (15, 15), (20, 20))


def _review(path: QPainterPath) -> None:
    path.addRoundedRect(QRectF(4, 4.5, 7.5, 15), 1.2, 1.2)
    for y, end in ((6, 20), (10, 20), (14, 20), (18, 17.5)):
        _lines(path, (15, y), (end, y))


def _admin(path: QPainterPath) -> None:
    _circle(path, 9, 8.5, 3.4)
    path.moveTo(3, 19.5)
    path.cubicTo(3, 15.5, 5.6, 14, 9, 14)
    path.cubicTo(12.4, 14, 15, 15.5, 15, 19.5)
    path.arcMoveTo(QRectF(12.4, 5.2, 6.6, 6.6), 120)
    path.arcTo(QRectF(12.4, 5.2, 6.6, 6.6), 120, -230)
    path.moveTo(17.4, 14.3)
    path.cubicTo(19.8, 15, 21, 16.7, 21, 19.5)


def _settings(path: QPainterPath) -> None:
    for y, knob in ((6.5, 15.5), (12, 8.5), (17.5, 13.5)):
        _lines(path, (4, y), (knob - 2, y))
        _circle(path, knob, y, 2)
        _lines(path, (knob + 2, y), (20, y))


_DRAW = {"import": _import, "queue": _queue, "search": _search, "review": _review,
         "admin": _admin, "settings": _settings}


def paint_icon(painter: QPainter, name: str, rect: QRectF, colour: QColor) -> None:
    """Draw icon ``name`` inside ``rect`` (unknown names draw nothing)."""
    draw = _DRAW.get(name)
    if draw is None:
        return
    path = QPainterPath()
    draw(path)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(rect.topLeft())
    painter.scale(rect.width() / UNITS, rect.height() / UNITS)
    pen = QPen(colour, 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)
    painter.restore()
