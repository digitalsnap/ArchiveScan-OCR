"""The light table and the loupe: the two parts every Silip screen is made of.

``LightPanel`` is the lit surface scans lie on. ``Loupe`` is the round glass that shows a
place on a page at reading size. The loupe holds one picture at a time; its rim and shadow
are drawn once per size and kept, so moving it costs one small scaled copy per step.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QSizePolicy, QWidget

from app.ui import motion
from app.ui.theme import GLASS, LIT_EDGE, LIT_LINE, LIT_MID, MUTED, PANEL_RADIUS, PAPER

COVER = QColor(0, 0, 0, 110)  # what a black mark covers: dark, the words still readable
WEAK_WASH = QColor(255, 203, 71, 95)  # words to check, see-through on the page


def paint_lit(painter: QPainter, rect: QRectF, radius: float = PANEL_RADIUS) -> None:
    """Draw a lit panel: white in the middle, cooler towards the edges, a thin outline."""
    light = QRadialGradient(QPointF(rect.center().x(), rect.top() + rect.height() * 0.4),
                            max(rect.width(), rect.height()) * 0.62)
    light.setColorAt(0.0, QColor(PAPER))
    light.setColorAt(0.55, QColor(LIT_MID))
    light.setColorAt(1.0, QColor(LIT_EDGE))
    painter.setPen(QPen(QColor(LIT_LINE), 1))
    painter.setBrush(light)
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


class LightPanel(QFrame):
    """The light table: scans and slides are laid on it."""

    _surface: QPixmap | None = None

    def paintEvent(self, event: QPaintEvent) -> None:
        """The lit surface, drawn once per size: whatever moves on the table (slides being
        scrolled, the loupe) then costs a plain copy."""
        ratio = self.devicePixelRatioF()
        size = self.size() * ratio
        if self._surface is None or self._surface.size() != size:
            self._surface = QPixmap(size)
            self._surface.setDevicePixelRatio(ratio)
            self._surface.fill(Qt.GlobalColor.transparent)
            painter = QPainter(self._surface)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint_lit(painter, QRectF(self.rect()))
            painter.end()
        painter = QPainter(self)
        part = QRectF(event.rect())
        painter.drawPixmap(part, self._surface,
                           QRectF(part.topLeft() * ratio, part.size() * ratio))
        painter.end()

    def hideEvent(self, event) -> None:
        """Keep no surface for a screen that is not shown."""
        super().hideEvent(event)
        self._surface = None


def paint_page_marks(painter: QPainter, weak: Sequence[QRectF], mark: QRectF | None,
                     scale: float) -> None:
    """Words to check washed in amber and the word in question outlined, in page pixels."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(WEAK_WASH)
    for rect in weak:
        painter.drawRect(rect)
    if mark is not None:
        pad = 5 / scale
        painter.setPen(QPen(QColor(GLASS), 2.4 / scale))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(mark.adjusted(-pad, -pad, pad, pad), pad, pad)


def paint_cover(painter: QPainter, box: QRectF, scale: float) -> None:
    """What a black mark covers: darkened exactly to the mark's edge, so a letter that sticks
    out is seen outside it. The outline is drawn inside the edge."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(COVER)
    painter.drawRect(box)
    half = 1.0 / scale
    painter.setPen(QPen(QColor(GLASS), 2 * half))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(box.adjusted(half, half, -half, -half))


class Loupe(QWidget):
    """A round glass over one place of a picture.

    ``look_at`` takes a place in the picture's own pixels. With ``glide`` the glass moves
    there in a quarter of a second, unless Windows is set to show no animations.
    """

    def __init__(self, diameter: int = 0, parent: QWidget | None = None,
                 rim: int = 12) -> None:
        super().__init__(parent)
        self.rim = rim
        self.shadow = 10
        self.zoom = 1.0  # screen pixels for one pixel of the picture
        self.message = ""
        self._picture: QPixmap | None = None
        self._centre = QPointF()
        self._mark: QRectF | None = None
        self._cover: QRectF | None = None
        self._weak: list[QRectF] = []
        self._frame: QPixmap | None = None
        self._frame_key: tuple[int, float] = (0, 0.0)
        self._glide = QVariantAnimation(self)
        self._glide.setDuration(motion.GLIDE_MS)
        self._glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._glide.valueChanged.connect(self._on_glide)
        self._diameter = diameter
        if diameter:
            self.setFixedSize(diameter, diameter)
        else:
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            self.setMinimumSize(170, 170)

    # ----------------------------------------------------------------- content
    def sizeHint(self) -> QSize:
        """The glass at a comfortable size when it has none of its own."""
        side = self._diameter or 360
        return QSize(side, side)

    def picture(self) -> QPixmap | None:
        """The picture under the glass."""
        return self._picture

    def centre(self) -> QPointF:
        """The place looked at, in the picture's pixels."""
        return QPointF(self._centre)

    def set_picture(self, picture: QPixmap | None, zoom: float = 1.0) -> None:
        """Put another picture under the glass (None: an empty glass)."""
        self._glide.stop()
        self._picture = picture if picture is not None and not picture.isNull() else None
        self.zoom = zoom
        self._mark, self._cover, self._weak = None, None, []
        self.update()

    def clear(self, message: str = "") -> None:
        """An empty glass, with a short message in it."""
        self.message = message
        self.set_picture(None)

    def set_marks(self, weak: Sequence[QRectF], mark: QRectF | None) -> None:
        """Words to check and the word in question, in the picture's pixels."""
        self._weak, self._mark = list(weak), mark
        self.update()

    def set_cover(self, box: QRectF | None) -> None:
        """The part of the picture a black mark covers, in the picture's pixels."""
        self._cover = box
        self.update()

    def look_at(self, x: float, y: float, glide: bool = False) -> None:
        """Move the glass over a place in the picture (kept on the picture)."""
        target = self._kept_on(QPointF(x, y))
        self._glide.stop()
        if glide and self.isVisible() and self._picture is not None and motion.allowed():
            self._glide.setStartValue(self._centre)
            self._glide.setEndValue(target)
            self._glide.start()
            return
        if target != self._centre:
            self._centre = target
            self.update()

    def _on_glide(self, value: QPointF) -> None:
        self._centre = value
        self.update()

    def _kept_on(self, point: QPointF) -> QPointF:
        """``point`` moved so that the glass mostly shows page, not table."""
        if self._picture is None:
            return point
        reach = 0.62 * self.glass_radius() / max(0.01, self.zoom)
        width, height = self._picture.width(), self._picture.height()
        x = min(max(point.x(), min(reach, width / 2)), max(width - reach, width / 2))
        y = min(max(point.y(), min(reach, height / 2)), max(height - reach, height / 2))
        return QPointF(x, y)

    # ----------------------------------------------------------------- drawing
    def glass_radius(self) -> float:
        """Radius of the glass inside the rim, in screen pixels."""
        return max(8.0, min(self.width(), self.height()) / 2 - self.shadow - self.rim)

    def glass_rect(self) -> QRectF:
        """The glass inside the rim."""
        radius = self.glass_radius()
        middle = QPointF(self.width() / 2, self.height() / 2 - self.shadow / 4)
        return QRectF(middle.x() - radius, middle.y() - radius, 2 * radius, 2 * radius)

    def _make_frame(self) -> QPixmap:
        """Shadow, rim and inner ring, with a clear hole (kept until the size changes)."""
        ratio = self.devicePixelRatioF()
        key = (self.width() * 10000 + self.height(), ratio)
        if self._frame is not None and self._frame_key == key:
            return self._frame
        frame = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
        frame.setDevicePixelRatio(ratio)
        frame.fill(Qt.GlobalColor.transparent)
        glass = self.glass_rect()
        middle, radius = glass.center(), glass.width() / 2
        painter = QPainter(frame)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        # shadow: soft, a little below the glass, only outside the rim
        drop = QPointF(middle.x(), middle.y() + self.shadow * 0.45)
        outer = radius + self.rim
        fade = QRadialGradient(drop, outer + self.shadow)
        edge = outer / (outer + self.shadow)
        fade.setColorAt(0, QColor(60, 40, 90, 90))
        fade.setColorAt(edge * 0.96, QColor(60, 40, 90, 80))
        fade.setColorAt(1, QColor(60, 40, 90, 0))
        painter.setBrush(fade)
        painter.drawEllipse(drop, outer + self.shadow, outer + self.shadow)
        # rim: light metal
        metal = QLinearGradient(middle.x() - outer, middle.y() - outer,
                                middle.x() + outer, middle.y() + outer)
        for stop, colour in ((0.0, "#FFFFFF"), (0.35, "#DAD4E5"), (0.6, "#F7F5FB"),
                             (1.0, "#A79DBA")):
            metal.setColorAt(stop, QColor(colour))
        painter.setBrush(metal)
        painter.setPen(QPen(QColor("#85799B"), 1))
        painter.drawEllipse(middle, outer - 0.5, outer - 0.5)
        # hole, then the ring that says "this is under the glass"
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(Qt.GlobalColor.black)
        painter.drawEllipse(middle, radius - 1, radius - 1)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        shade = QRadialGradient(middle, radius)
        shade.setColorAt(0.86, QColor(60, 40, 90, 0))
        shade.setColorAt(1.0, QColor(60, 40, 90, 46))
        painter.setBrush(shade)
        painter.drawEllipse(middle, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(GLASS), 2.5))
        painter.drawEllipse(middle, radius + 0.5, radius + 0.5)
        painter.end()
        self._frame, self._frame_key = frame, key
        return frame

    def paintEvent(self, _event: QPaintEvent) -> None:
        """The place under the glass, then the rim over its edge."""
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform)
        glass = self.glass_rect()
        round_glass = QPainterPath()
        round_glass.addEllipse(glass)
        painter.save()
        painter.setClipPath(round_glass)
        painter.fillRect(glass, QColor(LIT_MID if self._picture is not None else PAPER))
        if self._picture is not None:
            painter.translate(glass.center())
            painter.scale(self.zoom, self.zoom)
            painter.translate(-self._centre)
            reach = glass.width() / 2 / self.zoom
            seen = QRectF(self._centre.x() - reach, self._centre.y() - reach, 2 * reach,
                          2 * reach)
            part = seen.intersected(QRectF(self._picture.rect()))
            if not part.isEmpty():
                painter.drawPixmap(part, self._picture, part)
                paint_page_marks(painter, [r for r in self._weak if r.intersects(seen)],
                                 self._mark, self.zoom)
                if self._cover is not None:
                    paint_cover(painter, self._cover, self.zoom)
        painter.restore()
        if self._picture is None and self.message:
            painter.setPen(QColor(MUTED))
            inner = glass.width() * 0.16
            painter.drawText(glass.adjusted(inner, inner, -inner, -inner),
                             int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                             self.message)
        painter.drawPixmap(0, 0, self._make_frame())
        painter.end()


def paint_ring(painter: QPainter, centre: QPointF, radius: float) -> None:
    """The small ring that shows on a slide where the loupe is looking."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QBrush(QColor(255, 255, 255, 60)))
    painter.setPen(QPen(QColor(GLASS), 2.5))
    painter.drawEllipse(centre, radius, radius)
    painter.restore()
