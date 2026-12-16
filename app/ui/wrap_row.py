"""A row of buttons that goes on in another line when the window is too narrow for it."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem


class WrapRow(QLayout):
    """Buttons beside each other. Long words (Filipino) or an enlarged Windows (125 %) must
    not push a window wider than the screen, so what does not fit stands in a line below.
    Widgets added after :meth:`add_gap` stand at the right while everything fits in one."""

    def __init__(self, spacing: int = 8) -> None:
        super().__init__()
        self._items: list[QLayoutItem] = []
        self._gap: int | None = None
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def add_gap(self) -> None:
        """What follows stands at the right."""
        self._gap = len(self._items)

    # ----------------------------------------------------------------- what Qt asks
    def addItem(self, item: QLayoutItem) -> None:
        """Keep an item (Qt calls this for ``addWidget``)."""
        self._items.append(item)

    def count(self) -> int:
        """Number of items."""
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        """Item by position."""
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        """Give an item away."""
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        """It takes the width it is given, and no more height than its lines need."""
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self) -> bool:
        """The height depends on how many lines the width makes."""
        return True

    def heightForWidth(self, width: int) -> int:
        """Height of the lines at ``width``."""
        return self._arrange(QRect(0, 0, width, 0), move=False)

    def sizeHint(self) -> QSize:
        """Everything in one line."""
        sizes = [i.sizeHint() for i in self._items if not i.isEmpty()]
        width = sum(s.width() for s in sizes) + self.spacing() * max(0, len(sizes) - 1)
        return QSize(width, max((s.height() for s in sizes), default=0))

    def minimumSize(self) -> QSize:
        """The widest button alone."""
        sizes = [i.minimumSize() for i in self._items if not i.isEmpty()]
        return QSize(max((s.width() for s in sizes), default=0),
                     max((s.height() for s in sizes), default=0))

    def setGeometry(self, rect: QRect) -> None:
        """Place the items."""
        super().setGeometry(rect)
        self._arrange(rect, move=True)

    # ----------------------------------------------------------------- placing
    def _arrange(self, rect: QRect, move: bool) -> int:
        """Place the items in lines inside ``rect``; returns the height they take."""
        gap = self.spacing()
        shown = [(n, i, i.sizeHint()) for n, i in enumerate(self._items) if not i.isEmpty()]
        one_line = self.sizeHint().width() <= rect.width()
        x, y = rect.left(), rect.top()
        tallest = max((s.height() for _n, _i, s in shown), default=0)
        pushed = False
        for n, item, size in shown:
            width = min(size.width(), rect.width())
            if one_line:
                if self._gap is not None and n >= self._gap and not pushed:
                    pushed = True
                    x = rect.left() + rect.width() - sum(
                        s.width() + gap for m, _i, s in shown if m >= self._gap) + gap
            elif x > rect.left() and x + width > rect.left() + rect.width():
                x, y = rect.left(), y + tallest + gap
            if move:
                down = (tallest - size.height()) // 2  # a label stands level with the buttons
                item.setGeometry(QRect(QPoint(x, y + down), QSize(width, size.height())))
            x += width + gap
        return y + tallest - rect.top()
