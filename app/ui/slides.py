"""Slides: records or files laid out on the light table, and the side glass that shows the
one under the pointer at reading size."""

from __future__ import annotations

from PySide6.QtCore import (
    QItemSelectionModel,
    QModelIndex,
    QPersistentModelIndex,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QResizeEvent,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from app.ui.loupe import paint_ring
from app.ui.theme import CONTROL_EDGE, GLASS, INK, LIT_LINE, MOUNT, MUTED, PAPER, RULE, semibold

Index = QModelIndex | QPersistentModelIndex
PICTURE = QSize(168, 126)   # a slide's picture on screen
PAD = 9                     # white tile around the picture and its words
GAP = 12                    # between slides
RING = 20                   # the small "looking here" ring on a slide


def elided_lines(text: str, font: QFont, width: int, lines: int) -> list[str]:
    """``text`` broken into at most ``lines`` lines of ``width`` pixels, "…" at the cut."""
    if not text:
        return []
    metrics = QFontMetrics(font)
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    found: list[str] = []
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        start = line.textStart()
        if len(found) == lines - 1:
            found.append(metrics.elidedText(text[start:].replace("\n", " "),
                                            Qt.TextElideMode.ElideRight, width))
            break
        found.append(text[start:start + line.textLength()].strip())
    layout.endLayout()
    return found


def paint_focus(painter: QPainter, option: QStyleOptionViewItem, tile: QRectF) -> None:
    """A thin line round ``tile`` while the keyboard is on it: inside the edge of a chosen
    one, dashed round one that is not chosen yet."""
    if not option.state & QStyle.StateFlag.State_HasFocus:
        return
    chosen = bool(option.state & QStyle.StateFlag.State_Selected)
    painter.setPen(QPen(QColor(GLASS), 1 if chosen else 1.5,
                        Qt.PenStyle.SolidLine if chosen else Qt.PenStyle.DashLine))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    inside = tile.adjusted(4, 4, -4, -4) if chosen else tile
    painter.drawRoundedRect(inside, 7 if chosen else 10, 7 if chosen else 10)


class SlideDelegate(QStyledItemDelegate):
    """Draws one slide. Subclasses say what stands on it (:meth:`slide`)."""

    title_lines = 2

    def parts(self, index: Index) -> dict[str, object]:
        """What to draw: ``picture`` (QPixmap or None), ``note`` (words in an empty
        picture), ``mounted``, ``small`` (first line), ``title``, ``status`` (words),
        ``colour`` and optionally ``mark`` (a function drawing a mark at a point)."""
        raise NotImplementedError

    def sizeHint(self, option: QStyleOptionViewItem, _index: Index) -> QSize:
        """Every slide has the same size (the list relies on it)."""
        small = QFontMetrics(option.font).height()
        bold = QFontMetrics(semibold(option.font)).height()
        height = PICTURE.height() + 8 + small + 2 + self.title_lines * bold + 4 + small
        return QSize(PICTURE.width() + 2 * PAD + GAP, height + 2 * PAD + GAP)

    def tile(self, rect: QRect) -> QRect:
        """The white tile of a slide inside its cell."""
        return rect.adjusted(GAP // 2, GAP // 2, -GAP // 2, -GAP // 2)

    def picture_rect(self, rect: QRect) -> QRect:
        """The picture of a slide inside its cell."""
        tile = self.tile(rect)
        return QRect(tile.left() + PAD, tile.top() + PAD, PICTURE.width(), PICTURE.height())

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        """Tile when chosen or under the pointer, picture, reference, title, status."""
        parts = self.parts(index)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        under = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform)
        tile = QRectF(self.tile(option.rect))
        if chosen or under:
            painter.setPen(Qt.PenStyle.NoPen)
            for spread, alpha in ((5, 10), (3, 16), (1, 22)):
                painter.setBrush(QColor(60, 40, 90, alpha))
                painter.drawRoundedRect(tile.adjusted(-spread, 2 - spread, spread, 3 + spread),
                                        10 + spread, 10 + spread)
            painter.setBrush(QColor(PAPER))
            painter.setPen(QPen(QColor(GLASS), 2) if chosen else QPen(QColor(LIT_LINE), 1))
            painter.drawRoundedRect(tile, 10, 10)
        paint_focus(painter, option, tile)
        picture = QRectF(self.picture_rect(option.rect))
        self._paint_picture(painter, picture, parts, option.font)
        self._paint_words(painter, picture, parts, option.font)
        painter.restore()

    def _paint_picture(self, painter: QPainter, picture: QRectF, parts: dict[str, object],
                       font: QFont) -> None:
        painter.setBrush(QColor(PAPER))
        painter.setPen(QPen(QColor(CONTROL_EDGE if parts.get("mounted") else "#9AAAB3"), 1))
        painter.drawRect(picture.adjusted(0.5, 0.5, -0.5, -0.5))
        inside = picture.adjusted(1, 1, -1, -1)
        if parts.get("mounted"):  # an approved record: the slide is in its card frame
            painter.fillRect(inside, QColor(MOUNT))
            inside = inside.adjusted(7, 7, -7, -7)
            painter.fillRect(inside, QColor(PAPER))
        shown = parts.get("picture")
        if isinstance(shown, QPixmap):
            height = min(inside.height(), shown.height() * inside.width() / shown.width())
            source = QRectF(0, 0, shown.width(), height * shown.width() / inside.width())
            painter.drawPixmap(QRectF(inside.left(), inside.top(), inside.width(), height),
                               shown, source)
        elif parts.get("note"):
            painter.setPen(QColor(MUTED))
            painter.setFont(font)
            painter.drawText(inside.adjusted(8, 6, -8, -6),
                             int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                             str(parts["note"]))
        else:  # being read: plain paper with a few quiet lines
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(RULE))
            for n, share in enumerate((0.5, 0.36, 0.8, 0.8, 0.62)):
                width = inside.width() * share
                painter.drawRect(QRectF(inside.center().x() - width / 2,
                                        inside.top() + 16 + n * 15, width, 4))

    def _paint_words(self, painter: QPainter, picture: QRectF, parts: dict[str, object],
                     font: QFont) -> None:
        metrics = QFontMetrics(font)
        left, width, y = picture.left(), round(picture.width()), picture.bottom() + 8
        painter.setFont(font)
        painter.setPen(QColor(MUTED))
        painter.drawText(QPointF(left, y + metrics.ascent()), metrics.elidedText(
            str(parts.get("small", "")), Qt.TextElideMode.ElideRight, width))
        y += metrics.height() + 2
        bold = semibold(font)
        big = QFontMetrics(bold)
        painter.setFont(bold)
        painter.setPen(QColor(INK))
        for line in elided_lines(str(parts.get("title", "")), bold, width, self.title_lines):
            painter.drawText(QPointF(left, y + big.ascent()), line)
            y += big.height()
        y += 4
        mark = parts.get("mark")
        indent = 0
        if callable(mark):
            mark(painter, QPointF(left + 6, y + metrics.height() / 2))
            indent = 17
        painter.setPen(QColor(str(parts.get("colour", INK))))
        painter.drawText(QPointF(left + indent, y + big.ascent()), big.elidedText(
            str(parts.get("status", "")), Qt.TextElideMode.ElideRight, width - indent))


class SlideView(QListView):
    """Slides in rows that fill the width. Says which place on which slide the pointer (or
    the keyboard) is on, so the loupe can show it."""

    looked_at = Signal(int, float, float)  # row, then a place on the picture (0 to 1 each)

    def __init__(self, delegate: SlideDelegate, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("slides")
        self.slides = delegate
        delegate.setParent(self)
        self.setItemDelegate(delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setWordWrap(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalScrollBar().setSingleStep(40)
        self._ring: tuple[int, QPointF] | None = None

    def selectionCommand(self, index: QModelIndex, event=None
                         ) -> QItemSelectionModel.SelectionFlag:
        """Whole rows, so a table on the same selection shows the same rows."""
        return (super().selectionCommand(index, event)
                | QItemSelectionModel.SelectionFlag.Rows)

    def show_ring(self, row: int | None, x: float = 0.5, y: float = 0.5) -> None:
        """Show on slide ``row`` where the loupe looks (None: nowhere)."""
        old, self._ring = self._ring, None if row is None else (row, QPointF(x, y))
        for spot in (old, self._ring):
            if spot is not None and self.model() is not None:
                self.viewport().update(self.visualRect(self.model().index(spot[0], 0)))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Report the place under the pointer."""
        super().mouseMoveEvent(event)
        if event.buttons() != Qt.MouseButton.NoButton:
            return
        index = self.indexAt(event.position().toPoint())
        if not index.isValid():
            return
        picture = self.slides.picture_rect(self.visualRect(index))
        x = (event.position().x() - picture.left()) / picture.width()
        y = (event.position().y() - picture.top()) / picture.height()
        self.looked_at.emit(index.row(), min(1.0, max(0.0, x)), min(1.0, max(0.0, y)))

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Spread the slides over the width instead of leaving a gap at the right."""
        cell = self.slides.sizeHint(self._option(), QModelIndex())
        room = max(cell.width(), self.width() - 16)  # 16: the scroll bar, shown or not
        columns = max(1, room // cell.width())
        grid = QSize(room // columns, cell.height())
        if self.gridSize() != grid:
            self.setGridSize(grid)
        super().resizeEvent(event)

    def _option(self) -> QStyleOptionViewItem:
        option = QStyleOptionViewItem()
        self.initViewItemOption(option)
        return option

    def paintEvent(self, event) -> None:
        """The slides, then the ring on the one under the loupe."""
        super().paintEvent(event)
        if self._ring is None or self.model() is None:
            return
        row, spot = self._ring
        if row >= self.model().rowCount():
            return
        picture = self.slides.picture_rect(self.visualRect(self.model().index(row, 0)))
        centre = QPointF(picture.left() + spot.x() * picture.width(),
                         picture.top() + spot.y() * picture.height())
        centre.setX(min(max(centre.x(), picture.left() + RING), picture.right() - RING))
        centre.setY(min(max(centre.y(), picture.top() + RING), picture.bottom() - RING))
        painter = QPainter(self.viewport())
        paint_ring(painter, centre, RING)
        painter.end()
