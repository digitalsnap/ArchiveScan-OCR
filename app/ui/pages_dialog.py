"""Pages of a record: turn, move, take out, put back and split two-page spreads.

The pictures are small copies of the original pages, shown as they will be read. Nothing
changes until Save. The original files are never changed.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

import cv2
import numpy as np
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.data.models import Page, Record
from app.engine import imageio, pageops
from app.services.page_service import PageEdit
from app.ui.common import UiContext, hint, run_with_wait
from app.ui.dialogs import make_primary

PREVIEW = 640  # the originals are kept this small while the dialog is open
THUMB = 180
STATE_ROLE = Qt.ItemDataRole.UserRole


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

    def edit(self) -> PageEdit:
        return PageEdit(self.uuid, self.rotation, self.part, self.removed, self.read_anyway,
                        self.split_of)


def _pixmap(image: np.ndarray) -> QPixmap:
    height, width = image.shape[:2]
    data = np.ascontiguousarray(image)
    qimage = QImage(data.data, width, height, 3 * width, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimage.copy())


class PagesDialog(QDialog):
    """Change the pages of one record; :attr:`edits` holds the result after Save."""

    def __init__(self, ctx: UiContext, record: Record, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.record = record
        self.setWindowTitle(self.tr("Pages of {ref}").format(ref=record.ref_no))
        self.resize(980, 640)
        self.edits: list[PageEdit] = []
        self.previews: dict[tuple[str, int], imageio.PageImage] = {}
        self.states: dict[int, PageState] = {}  # items hold a number: it survives a drag

        layout = QVBoxLayout(self)
        layout.addWidget(hint(self.tr(
            "Drag pages to put them in order. Moving and taking out pages keeps the text "
            "already checked. Pages that are turned, split, put back or read anyway are read "
            "again, and only they. The original scans are never changed.")))
        self.list = QListWidget()
        # list mode laid out in rows: dragging reorders the pages (icon mode only moves
        # pictures around)
        self.list.setViewMode(QListView.ViewMode.ListMode)
        self.list.setFlow(QListView.Flow.LeftToRight)
        self.list.setWrapping(True)
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setGridSize(QSize(THUMB + 30, THUMB + 54))
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setWordWrap(True)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.model().rowsMoved.connect(lambda *_: self._relabel())
        layout.addWidget(self.list, 1)

        tools = QHBoxLayout()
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
            tools.addWidget(button)
        tools.addStretch(1)
        layout.addLayout(tools)

        buttons = QDialogButtonBox()
        self.save_button = make_primary(buttons.addButton(
            self.tr("Save"), QDialogButtonBox.ButtonRole.AcceptRole))
        buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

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
                    scan = imageio.load_page(docs.abs_path(page.source_file),
                                             page.source_page_index)
                    scale = PREVIEW / max(scan.image.shape[:2])
                    image = scan.image
                    if scale < 1:
                        image = cv2.resize(image, None, fx=scale, fy=scale,
                                           interpolation=cv2.INTER_AREA)
                    previews[key] = dataclasses.replace(scan, image=image, words=None)
                ocr = docs.latest_ocr(page.id)
                rows.append((page, ocr.rotation if ocr else 0))
            return rows, previews

        rows, self.previews = run_with_wait(self, self.windowTitle(),
                                            self.tr("Getting the pages ready…"), work)
        for page, auto in rows:
            shown = page.user_rotation if page.user_rotation is not None else auto
            self._add(PageState(page.uuid, (page.source_file, page.source_page_index),
                                page.user_rotation, shown % 360, page.part,
                                page.removed_at is not None, page.read_anyway, page.blank))
        self._relabel()
        self._update_buttons()
        return True

    def _add(self, state: PageState, row: int | None = None) -> QListWidgetItem:
        item = QListWidgetItem()
        key = len(self.states)
        self.states[key] = state
        item.setData(STATE_ROLE, key)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDragEnabled)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
        if row is None:
            self.list.addItem(item)
        else:
            self.list.insertItem(row, item)
        self._draw(item)
        return item

    def _draw(self, item: QListWidgetItem) -> None:
        state = self.state(item)
        preview = self.previews[state.key]
        image = pageops.thumbnail(preview, state.shown_rotation, state.part, THUMB)
        if state.removed:
            image = (image.astype(np.uint16) // 3 + 170).astype(np.uint8)  # faded
        item.setIcon(QIcon(_pixmap(image)))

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
            item.setText(label + (f"\n({', '.join(notes)})" if notes else ""))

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
        self.left_button.setEnabled(some)
        self.right_button.setEnabled(some)
        self.remove_button.setEnabled(some)
        self.remove_button.setText(self.tr("Put back") if some and all(s.removed for s in selected)
                                   else self.tr("Take out"))
        one = selected[0] if len(selected) == 1 else None
        self.split_button.setEnabled(one is not None and not one.part and not one.removed)
        self.join_button.setEnabled(one is not None and bool(one.part))
        blank = [s for s in selected if s.blank and not s.removed]
        self.read_button.setEnabled(bool(blank))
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
            self._draw(item)
        self._relabel()

    def toggle_removed(self) -> None:
        """Take the selected pages out, or put them back."""
        selected = self._selected()
        put_back = all(self.state(i).removed for i in selected)
        for item in selected:
            self.state(item).removed = not put_back
            self._draw(item)
        if not put_back and all(self.state(i).removed for i in self._items()):
            for item in selected:  # a record keeps at least one page
                self.state(item).removed = False
                self._draw(item)
        self._relabel()
        self._update_buttons()

    def split(self) -> None:
        """Cut the selected page in two at its fold."""
        (item,) = self._selected()
        state = self.state(item)
        state.part = "left"
        state.rotation = state.shown_rotation  # halves keep the turn they were cut at
        self._draw(item)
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
            self._draw(left)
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
