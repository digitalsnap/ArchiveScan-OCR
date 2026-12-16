"""Draw the small images the stylesheet uses for drop-down lists, number boxes, tick boxes
and radio buttons.

Qt stops drawing its own arrows, ticks and dots once those parts are restyled, so the theme
supplies these. Run after changing the colours below:

    python tools/ui_icons.py

Writes resources/icons/{chevron-down,chevron-up,check,dot}[-disabled][@2x].png
(1x and 2x for high-DPI screens).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "resources" / "icons"
WIDTH, HEIGHT = 10, 6  # logical pixels
INK, TICK, DOT = "#231A2D", "#FFFFFF", "#4B3B5C"  # as in app.ui.theme: INK, PAPER, PLUM
DISABLED = "#8F879A"


def chevron(direction: str, colour: str, scale: int) -> QImage:
    """A two-stroke chevron pointing ``direction`` ("down" or "up")."""
    image = QImage(WIDTH * scale, HEIGHT * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(colour), 1.6 * scale)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    inset = 1.2 * scale
    top, bottom = inset, HEIGHT * scale - inset
    left, right, middle = inset, WIDTH * scale - inset, WIDTH * scale / 2
    if direction == "up":
        top, bottom = bottom, top
    painter.drawPolyline([QPointF(left, top), QPointF(middle, bottom), QPointF(right, top)])
    painter.end()
    return image


def check(colour: str, scale: int) -> QImage:
    """A tick for a ticked box (10 x 8 logical pixels)."""
    image = QImage(10 * scale, 8 * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(colour), 1.8 * scale)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawPolyline([QPointF(1.2 * scale, 4.2 * scale), QPointF(3.8 * scale, 6.6 * scale),
                          QPointF(8.8 * scale, 1.4 * scale)])
    painter.end()
    return image


def dot(colour: str, scale: int) -> QImage:
    """The filled centre of a chosen radio button (8 x 8 logical pixels)."""
    image = QImage(8 * scale, 8 * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colour))
    painter.drawEllipse(QRectF(0.5 * scale, 0.5 * scale, 7 * scale, 7 * scale))
    painter.end()
    return image


def main() -> int:
    """Write every image."""
    _app = QGuiApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    drawings = {
        "chevron-down": (lambda colour, scale: chevron("down", colour, scale), INK),
        "chevron-up": (lambda colour, scale: chevron("up", colour, scale), INK),
        "check": (check, TICK),
        "dot": (dot, DOT),
    }
    for name, (draw, normal) in drawings.items():
        for suffix, colour in (("", normal), ("-disabled", DISABLED)):
            for scale, tag in ((1, ""), (2, "@2x")):
                path = OUT / f"{name}{suffix}{tag}.png"
                draw(colour, scale).save(str(path))
                print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
