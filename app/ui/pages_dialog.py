"""Pages of a record: turn, move, take out, put back and split two-page spreads.

The pictures are small copies of the original pages, shown as they will be read. Nothing
changes until Save. The original files are never changed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import (
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from app.data.models import Page, Record
from app.engine import imageio, pageops
from app.services.page_service import PageEdit
from app.ui.common import UiContext, hint, page_title, run_with_wait
from app.ui.dialogs import make_primary
from app.ui.loupe import LightPanel, Loupe, paint_ring
from app.ui.previews import to_qimage
from app.ui.slides import paint_focus
from app.ui.theme import GLASS, INK, LIT_LINE, MUTED, PAPER, semibold
from app.ui.wrap_row import WrapRow

THUMB = 156
PREVIEW = THUMB * 2  # the copies kept while the dialog is open (a record can have 100 pages)
RING = 18
STATE_ROLE = Qt.ItemDataRole.UserRole
Index = QModelIndex | QPersistentModelIndex


@dataclass
class PageState:
    """One page in the dialog: the page as it is set, and what it is set to."""

    uuid: str                  # "" for a right half made here
    key: tuple[str, int]       # original file and page in it: halves of a spread share it
    rotation: int | None
    shown_rotation: int        # the turn the page is read with (automatic or set)
    part: str = ""
    removed: bool = False
    read_anyway: bool = False
    blank: bool = False
    split_of: str = ""
    was_out: bool = False      # taken out earlier: putting it back reads it again

    def edit(self) -> PageEdit:
        return PageEdit(self.uuid, self.rotation, self.part, self.removed, self.read_anyway,
                        self.split_of)


class PageSlides(QStyledItemDelegate):
    """One page as a slide: the whole page, its number, and what is special about it."""

    def __init__(self, pictures: dict[int, QPixmap], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pictures = pictures

    def sizeHint(self, option: QStyleOptionViewItem, _index: Index) -> QSize:
        """Every page has the same cell (the list relies on it)."""
        return QSize(THUMB + 26, THUMB + 26 + 2 * QFontMetrics(semibold(option.font)).height())

    def picture_rect(self, cell: QRect, index: Index) -> QRectF:
        """Where a page's picture stands in its cell."""
        picture = self.pictures.get(index.data(STATE_ROLE))
        size = picture.size() if picture is not None else QSize(THUMB * 2 // 3, THUMB)
        return QRectF(cell.center().x() - size.width() / 2,
                      cell.top() + 10 + (THUMB - size.height()) / 2, size.width(),
                      size.height())

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        """Tile when chosen or under the pointer, the page, its words."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        if chosen or option.state & QStyle.StateFlag.State_MouseOver:
            painter.setPen(QPen(QColor(GLASS if chosen else LIT_LINE), 2 if chosen else 1))
            painter.setBrush(QColor(PAPER))
            painter.drawRoundedRect(QRectF(option.rect).adjusted(3, 3, -3, -3), 10, 10)
        paint_focus(painter, option, QRectF(option.rect).adjusted(4, 4, -4, -4))
        place = self.picture_rect(option.rect, index)
        picture = self.pictures.get(index.data(STATE_ROLE))
        if picture is not None:
            painter.drawPixmap(place.topLeft(), picture)
        painter.setPen(QPen(QColor("#9AAAB3"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(place.adjusted(-0.5, -0.5, 0.5, 0.5))
        name, _line, note = str(index.data(Qt.ItemDataRole.DisplayRole) or "").partition("\n")
        bold = semibold(option.font)
        metrics = QFontMetrics(bold)
        words = QRectF(option.rect.left() + 8, option.rect.top() + THUMB + 14,
                       option.rect.width() - 16, metrics.height())
        painter.setFont(bold)
        painter.setPen(QColor(INK))
        painter.drawText(words, int(Qt.AlignmentFlag.AlignCenter), name)
        painter.setFont(option.font)
        painter.setPen(QColor(MUTED))
        painter.drawText(words.translated(0, metrics.height()),
                         int(Qt.AlignmentFlag.AlignCenter), QFontMetrics(option.font).elidedText(
                             note, Qt.TextElideMode.ElideRight, round(words.width())))
        painter.restore()


class PageList(QListWidget):
    """The pages in rows; dragging puts them in order. Says which place of which page the
    pointer is on."""

    looked_at = Signal(int, float, float)  # row, then a place on the page (0 to 1 each)
    left = Signal()  # the pointer went away

    def __init__(self, slides: PageSlides, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("slides")
        self.setAccessibleName(self.tr("Pages"))
        self.slides = slides
        self.setItemDelegate(slides)
        # list mode laid out in rows: dragging reorders the pages (icon mode only moves
        # pictures around)
        self.setViewMode(QListView.ViewMode.ListMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMouseTracking(True)
        self._ring: tuple[QPersistentModelIndex, QPointF] | None = None

    def show_ring(self, row: int, x: float, y: float) -> None:
        """Show where on a page the loupe looks."""
        self._ring = (QPersistentModelIndex(self.model().index(row, 0)), QPointF(x, y))
        self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        """Report the place under the pointer (not while dragging)."""
        super().mouseMoveEvent(event)
        index = self.indexAt(event.position().toPoint())
        if event.buttons() != Qt.MouseButton.NoButton or not index.isValid():
            return
        place = self.slides.picture_rect(self.visualRect(index), index)
        x = (event.position().x() - place.left()) / max(1.0, place.width())
        y = (event.position().y() - place.top()) / max(1.0, place.height())
        self.looked_at.emit(index.row(), min(1.0, max(0.0, x)), min(1.0, max(0.0, y)))

    def leaveEvent(self, event) -> None:
        """Back to the page the buttons act on."""
        super().leaveEvent(event)
        self.left.emit()

    def paintEvent(self, event) -> None:
        """The pages, then the ring on the one under the loupe."""
        super().paintEvent(event)
        if self._ring is None or not self._ring[0].isValid():
            return
        index, spot = self._ring
        place = self.slides.picture_rect(self.visualRect(self.model().index(index.row(), 0)),
                                         index)
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_ring(painter, QPointF(place.left() + spot.x() * place.width(),
                                    place.top() + spot.y() * place.height()), RING)
        painter.end()


class PagesDialog(QDialog):
    """Change the pages of one record; :attr:`edits` holds the result after Save."""

    def __init__(self, ctx: UiContext, record: Record, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.record = record
        self.setWindowTitle(self.tr("Pages of {ref}").format(ref=record.ref_no))
        self.resize(1180, 670)
        self.edits: list[PageEdit] = []
        self.previews: dict[tuple[str, int], imageio.PageImage] = {}
        self.states: dict[int, PageState] = {}  # items hold a number: it survives a drag
        self.pictures: dict[int, QPixmap] = {}  # by the same number
        self._shown: QPersistentModelIndex | None = None  # the page under the loupe
        self._spot = (0.5, 0.3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)
        layout.addLayout(self._build_head())
        panel = LightPanel()
        row = QHBoxLayout(panel)
        row.setContentsMargins(12, 12, 12, 12)
        self.list = PageList(PageSlides(self.pictures, self))
        self.list.looked_at.connect(self._look_at)
        self.list.left.connect(lambda: self._look_at(self.list.currentRow(), *self._spot))
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.currentRowChanged.connect(lambda n: self._look_at(n, *self._spot))
        self.list.model().rowsMoved.connect(lambda *_: self._relabel())
        row.addWidget(self.list, 1)
        side = QVBoxLayout()
        self.loupe = Loupe()
        self.loupe.setFixedWidth(330)
        side.addWidget(self.loupe, 1)
        self.page_label = QLabel()
        self.page_label.setObjectName("glassTitle")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(self.page_label)
        self.note_label = QLabel()
        self.note_label.setObjectName("hint")
        self.note_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(self.note_label)
        row.addLayout(side)
        layout.addWidget(panel, 1)
        self.may_read = ctx.services.licence.allows_new_work()
        if not self.may_read:  # said before the work is done, not after Save
            note = QLabel(self.tr(
                "Pages cannot be turned, split, joined or put back now, because they would have "
                "to be read again, and that needs the trial or a licence (Help > Licence). "
                "Moving and taking out pages still works."))
            note.setObjectName("warning")
            note.setWordWrap(True)
            layout.addWidget(note)
        layout.addLayout(self._build_tools())
        ctx.previews.ready.connect(self._on_picture)

    def _build_head(self) -> QHBoxLayout:
        head = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(page_title(self.windowTitle()))
        words.addWidget(hint(self.tr(
            "Drag pages to put them in order. Moving and taking out pages keeps the text "
            "already checked. Pages that are turned, split, put back or read anyway are read "
            "again, and only they. The original scans are never changed.")))
        head.addLayout(words, 1)
        head.addSpacing(16)
        cancel = QPushButton(self.tr("Cancel"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        head.addWidget(cancel, 0, Qt.AlignmentFlag.AlignTop)
        self.save_button = make_primary(QPushButton(self.tr("Save")))
        self.save_button.clicked.connect(self._save)
        head.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignTop)
        return head

    def _build_tools(self) -> WrapRow:
        tools = WrapRow()
        self.earlier_button = QPushButton(self.tr("Move earlier"))
        self.earlier_button.clicked.connect(lambda: self.move(-1))
        self.later_button = QPushButton(self.tr("Move later"))
        self.later_button.clicked.connect(lambda: self.move(1))
        self.left_button = QPushButton(self.tr("Turn left"))
        self.left_button.clicked.connect(lambda: self.turn(-90))
        self.right_button = QPushButton(self.tr("Turn right"))
        self.right_button.clicked.connect(lambda: self.turn(90))
        self.remove_button = QPushButton(self.tr("Take out"))
        self.remove_button.clicked.connect(self.toggle_removed)
        self.split_button = QPushButton(self.tr("Split two-page spread"))
        self.split_button.clicked.connect(self.split)
        self.join_button = QPushButton(self.tr("Join halves"))
        self.join_button.clicked.connect(self.join)
        self.read_button = QPushButton(self.tr("Read anyway"))
        self.read_button.setToolTip(self.tr("Read a page that was skipped because it looked "
                                            "blank."))
        self.read_button.clicked.connect(self.toggle_read_anyway)
        for button in (self.earlier_button, self.later_button, self.left_button,
                       self.right_button, self.remove_button,
                       self.split_button, self.join_button, self.read_button):
            button.setAutoDefault(False)
            tools.addWidget(button)
        return tools

    def done(self, result: int) -> None:
        """Let the pages' pictures go with the dialog."""
        self.ctx.previews.forget_files()
        super().done(result)

    # ----------------------------------------------------------------- the loupe
    def _look_at(self, row: int, x: float, y: float) -> None:
        """Show a place of a page under the loupe."""
        item = self.list.item(row)
        if item is None:
            return
        self._spot = (x, y)
        self._shown = QPersistentModelIndex(self.list.model().index(row, 0))
        self.list.show_ring(row, x, y)
        self._show_page()

    def _show_page(self) -> None:
        item = self.list.item(self._shown.row()) if self._shown is not None else None
        if item is None:
            return
        name, _line, note = item.text().partition("\n")
        self.page_label.setText(name)
        self.note_label.setText(note)
        state = self.state(item)
        page = self.ctx.previews.file_page(
            self.ctx.services.documents.abs_path(state.key[0]), state.key[1],
            state.shown_rotation, state.part)
        if page is None:
            self.loupe.clear("")
            return
        if self.loupe.picture() is None or self.loupe.picture().cacheKey() != page.cacheKey():
            self.loupe.set_picture(page)
        self.loupe.zoom = 2 * self.loupe.glass_radius() / (0.5 * page.width())
        self.loupe.look_at(self._spot[0] * page.width(), self._spot[1] * page.height())

    def _on_picture(self, kind: str, _record_id: int) -> None:
        if kind == "page" and self.isVisible() and self.loupe.picture() is None:
            self._show_page()

    # ----------------------------------------------------------------- loading
    def load(self) -> bool:
        """Read small copies of the pages (behind a wait box). False if that failed."""
        docs = self.ctx.services.documents
        pages = docs.pages(self.record.id, include_removed=True)

        def work() -> tuple[list[tuple[Page, int]], dict[tuple[str, int], imageio.PageImage]]:
            previews: dict[tuple[str, int], imageio.PageImage] = {}
            rows = []
            for page in pages:
                key = (page.source_file, page.source_page_index)
                if key not in previews:
                    previews[key] = imageio.PageImage(imageio.page_preview(
                        docs.abs_path(page.source_file), page.source_page_index, PREVIEW),
                        page.dpi, page.source_page_index)
                ocr = docs.latest_ocr(page.id)
                rows.append((page, ocr.rotation if ocr else 0))
            return rows, previews

        rows, self.previews = run_with_wait(self, self.windowTitle(),
                                            self.tr("Getting the pages ready…"), work)
        for page, auto in rows:
            shown = page.user_rotation if page.user_rotation is not None else auto
            self._add(PageState(page.uuid, (page.source_file, page.source_page_index),
                                page.user_rotation, shown % 360, page.part,
                                page.removed_at is not None, page.read_anyway, page.blank,
                                was_out=page.removed_at is not None))
        self._relabel()
        self._update_buttons()
        self._look_at(0, *self._spot)
        self.list.setFocus()
        return True

    def _add(self, state: PageState, row: int | None = None) -> QListWidgetItem:
        item = QListWidgetItem()
        key = len(self.states)
        self.states[key] = state
        self._draw(key)
        item.setData(STATE_ROLE, key)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDragEnabled)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
        if row is None:
            self.list.addItem(item)
        else:
            self.list.insertItem(row, item)
        return item

    def _draw(self, key: int) -> None:
        """Make a page's picture as the page is set now."""
        state = self.states[key]
        preview = self.previews[state.key]
        image = pageops.thumbnail(preview, state.shown_rotation, state.part, THUMB)
        if state.removed:
            image = (image.astype(np.uint16) // 3 + 170).astype(np.uint8)  # faded
        self.pictures[key] = QPixmap.fromImage(to_qimage(image))
        self.list.viewport().update()

    def _relabel(self) -> None:
        n = 0
        for item in self._items():
            state = self.state(item)
            notes = []
            if state.removed:
                notes.append(self.tr("taken out"))
            else:
                n += 1
            if state.part:
                notes.append(self.tr("left half") if state.part == "left"
                             else self.tr("right half"))
            if state.blank and not state.read_anyway and not state.removed:
                notes.append(self.tr("blank, not read"))
            if state.read_anyway:
                notes.append(self.tr("to be read"))
            label = self.tr("Page {n}").format(n=n) if not state.removed else "—"
            item.setText(label + (f"\n{', '.join(notes)}" if notes else ""))
        self._show_page()

    # ----------------------------------------------------------------- helpers
    def _items(self) -> list[QListWidgetItem]:
        return [self.list.item(row) for row in range(self.list.count())]

    def state(self, item: QListWidgetItem) -> PageState:
        """The page an item shows."""
        return self.states[int(item.data(STATE_ROLE))]

    def _selected(self) -> list[QListWidgetItem]:
        return [i for i in self._items() if i.isSelected()]

    def _halves(self, state: PageState) -> list[QListWidgetItem]:
        return [i for i in self._items() if self.state(i).key == state.key
                and self.state(i).part]

    def _update_buttons(self) -> None:
        selected = [self.state(i) for i in self._selected()]
        some = bool(selected)
        rows = sorted(self.list.row(i) for i in self._selected())
        self.earlier_button.setEnabled(some and rows[0] > 0)
        self.later_button.setEnabled(some and rows[-1] < self.list.count() - 1)
        self.left_button.setEnabled(some and self.may_read)
        self.right_button.setEnabled(some and self.may_read)
        self.remove_button.setEnabled(some and (self.may_read or not (
            all(s.removed for s in selected) and any(s.was_out for s in selected))))
        self.remove_button.setText(self.tr("Put back") if some and all(s.removed for s in selected)
                                   else self.tr("Take out"))
        one = selected[0] if len(selected) == 1 else None
        self.split_button.setEnabled(self.may_read and one is not None and not one.part
                                     and not one.removed)
        self.join_button.setEnabled(self.may_read and one is not None and bool(one.part))
        blank = [s for s in selected if s.blank and not s.removed]
        self.read_button.setEnabled(self.may_read and bool(blank))
        self.read_button.setText(self.tr("Do not read") if blank and all(
            s.read_anyway for s in blank) else self.tr("Read anyway"))

    # ----------------------------------------------------------------- changes
    def move(self, step: int) -> None:
        """Move the selected pages one place earlier (-1) or later (1)."""
        rows = sorted((self.list.row(i) for i in self._selected()), reverse=step > 0)
        if not rows or not 0 <= rows[0] + step < self.list.count():
            return
        for row in rows:
            item = self.list.takeItem(row)
            self.list.insertItem(row + step, item)
            item.setSelected(True)
            self.list.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)
        self._relabel()
        self._update_buttons()

    def turn(self, degrees: int) -> None:
        """Turn the selected pages (both halves of a split spread turn together)."""
        items: list[QListWidgetItem] = []
        for item in self._selected():
            state = self.state(item)
            for other in (self._halves(state) if state.part else [item]):
                if other not in items:
                    items.append(other)
        for item in items:
            state = self.state(item)
            state.shown_rotation = (state.shown_rotation + degrees) % 360
            state.rotation = state.shown_rotation
            self._draw(int(item.data(STATE_ROLE)))
        self._relabel()

    def toggle_removed(self) -> None:
        """Take the selected pages out, or put them back."""
        selected = self._selected()
        put_back = all(self.state(i).removed for i in selected)
        for item in selected:
            self.state(item).removed = not put_back
            self._draw(int(item.data(STATE_ROLE)))
        if not put_back and all(self.state(i).removed for i in self._items()):
            for item in selected:  # a record keeps at least one page
                self.state(item).removed = False
                self._draw(int(item.data(STATE_ROLE)))
        self._relabel()
        self._update_buttons()

    def split(self) -> None:
        """Cut the selected page in two at its fold."""
        (item,) = self._selected()
        state = self.state(item)
        state.part = "left"
        state.rotation = state.shown_rotation  # halves keep the turn they were cut at
        self._draw(int(item.data(STATE_ROLE)))
        right = PageState("", state.key, state.rotation, state.shown_rotation, "right",
                          split_of=state.uuid)
        self._add(right, self.list.row(item) + 1)
        self._relabel()
        self._update_buttons()

    def join(self) -> None:
        """Make a split spread one page again."""
        (item,) = self._selected()
        halves = self._halves(self.state(item))
        left = next((i for i in halves if self.state(i).part == "left"), None)
        for half in halves:
            if half is not left:
                self.list.takeItem(self.list.row(half))
        if left is not None:
            self.state(left).part = ""
            self._draw(int(left.data(STATE_ROLE)))
            left.setSelected(True)
        self._relabel()
        self._update_buttons()

    def toggle_read_anyway(self) -> None:
        """Read (or no longer read) selected pages that were skipped as blank."""
        blank = [i for i in self._selected() if self.state(i).blank]
        on = not all(self.state(i).read_anyway for i in blank)
        for item in blank:
            self.state(item).read_anyway = on
        self._relabel()
        self._update_buttons()

    def _save(self) -> None:
        self.edits = [self.state(i).edit() for i in self._items()]
        self.accept()
