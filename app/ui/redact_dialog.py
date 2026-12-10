"""Redacted copy: mark what to black out, then export a copy to release.

Click a word on the page to black it out (click again to bring it back), or switch on
"Draw a box" and drag over an area (a signature, a photo). "Find" proposes ID and contact
numbers, birth dates and the names of the office's list; untick what should stay. The
marks are kept with the record. The redacted copy is made from approved records only.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGraphicsRectItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.data.models import FINAL_STATUSES, Page, Record
from app.engine.ocr.base import OcrWord
from app.engine.redact import box_of
from app.services.errors import ServiceError
from app.services.export_service import ExportResult
from app.services.redaction_service import Mark
from app.ui.common import UiContext, busy, hint, run_with_wait
from app.ui.dialogs import make_primary
from app.ui.messages import show_error
from app.ui.scan_view import ScanView

MARK_ROLE = Qt.ItemDataRole.UserRole


class RedactView(ScanView):
    """The page with its black boxes; draws new boxes when :attr:`drawing` is on."""

    box_drawn = Signal(QRectF)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.drawing = False
        self._start: QPoint | None = None
        self._band: QGraphicsRectItem | None = None
        self._boxes: list[QGraphicsRectItem] = []

    def set_drawing(self, on: bool) -> None:
        """Drag draws a box (on) or moves the page (off)."""
        self.drawing = on
        self.setDragMode(QGraphicsView.DragMode.NoDrag if on
                         else QGraphicsView.DragMode.ScrollHandDrag)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor if on
                                  else Qt.CursorShape.OpenHandCursor)

    def clear_page(self, message: str = "") -> None:
        """The scene deletes its items: forget the boxes first."""
        self._boxes, self._band, self._start = [], None, None
        super().clear_page(message)

    def set_page(self, image_path, words, weak=None) -> bool:
        """The scene deletes its items: forget the boxes first."""
        self._boxes, self._band, self._start = [], None, None
        return super().set_page(image_path, words, weak)

    def show_boxes(self, marks: list[tuple[Mark, bool]]) -> None:
        """Draw marks: black when they will be blacked out, outlined when not ticked."""
        for item in self._boxes:
            self.scene().removeItem(item)
        self._boxes = []
        if self._pixmap is None:
            return
        for mark, on in marks:
            left, top, width, height = mark.box
            pen = QPen(QColor(200, 30, 30), 2)
            pen.setCosmetic(True)
            brush = QBrush(QColor(0, 0, 0, 200)) if on else QBrush(Qt.BrushStyle.NoBrush)
            item = self.scene().addRect(QRectF(left, top, width, height), pen, brush)
            item.setZValue(3)
            self._boxes.append(item)

    def mousePressEvent(self, event) -> None:
        """Start a box when drawing."""
        if self.drawing and event.button() == Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()
            pen = QPen(QColor(200, 30, 30), 2, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            self._band = self.scene().addRect(QRectF(), pen)
            self._band.setZValue(4)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        """Stretch the box being drawn."""
        if self.drawing and self._start is not None and self._band is not None:
            self._band.setRect(self._scene_rect(self._start, event.position().toPoint()))
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        """Finish the box being drawn."""
        if self.drawing and self._start is not None:
            rect = self._scene_rect(self._start, event.position().toPoint())
            if self._band is not None and self._band.scene() is not None:
                self.scene().removeItem(self._band)
            self._start, self._band = None, None
            if rect.width() >= 4 and rect.height() >= 4:
                self.box_drawn.emit(rect)
            return
        super().mouseReleaseEvent(event)

    def _scene_rect(self, a: QPoint, b: QPoint) -> QRectF:
        rect = QRectF(self.mapToScene(a), self.mapToScene(b)).normalized()
        if self._pixmap is not None:
            rect = rect.intersected(self._pixmap.boundingRect())
        return rect


class RedactDialog(QDialog):
    """Mark and export a redacted copy of one record."""

    def __init__(self, ctx: UiContext, record: Record, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.record = record
        self.setWindowTitle(self.tr("Redacted copy of {ref}").format(ref=record.ref_no))
        self.resize(1200, 780)
        service = ctx.services.redactions
        self.pages: list[Page]
        self.words: dict[int, list[OcrWord]]
        self.pages, self.words = service.page_words(record.id)
        self.result: ExportResult | None = None
        self.changed = False

        layout = QVBoxLayout(self)
        layout.addWidget(hint(self.tr(
            "Click a word to black it out, or turn on Draw a box and drag over an area. "
            "Find proposes ID and contact numbers, birth dates and the names on the office's "
            "list: untick what may stay. Everything blacked out is left out of the copy's "
            "text and burned into its page pictures; the record itself is not changed.")))
        bar = QHBoxLayout()
        self.page_box = QComboBox()
        for n in range(len(self.pages)):
            self.page_box.addItem(self.tr("Page {n} of {total}").format(
                n=n + 1, total=len(self.pages)))
        self.page_box.currentIndexChanged.connect(self._show_page)
        bar.addWidget(self.page_box)
        self.draw_button = QPushButton(self.tr("Draw a box"))
        self.draw_button.setCheckable(True)
        self.draw_button.toggled.connect(lambda on: self.view.set_drawing(on))
        bar.addWidget(self.draw_button)
        self.find_button = QPushButton(self.tr("Find ID numbers and listed names"))
        self.find_button.clicked.connect(self.find)
        bar.addWidget(self.find_button)
        bar.addStretch(1)
        layout.addLayout(bar)

        # pages read again since they were marked: their boxes are looked at before a copy
        self.stale: set[int] = set()
        self.seen: set[int] = set()
        self.stale_bar = QWidget()
        stale_layout = QHBoxLayout(self.stale_bar)
        stale_layout.setContentsMargins(0, 0, 0, 0)
        self.stale_label = QLabel()
        self.stale_label.setObjectName("warning")
        self.stale_label.setWordWrap(True)
        stale_layout.addWidget(self.stale_label, 1)
        self.checked_button = QPushButton(self.tr("Boxes checked"))
        self.checked_button.clicked.connect(self.boxes_checked)
        stale_layout.addWidget(self.checked_button)
        self.stale_bar.hide()
        layout.addWidget(self.stale_bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.view = RedactView()
        self.view.word_clicked.connect(self._toggle_word)
        self.view.box_drawn.connect(self._add_box)
        split.addWidget(self.view)
        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(6, 0, 0, 0)
        self.list = QListWidget()
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.currentRowChanged.connect(self._go_to_mark)
        side_layout.addWidget(self.list, 1)
        self.remove_button = QPushButton(self.tr("Remove mark"))
        self.remove_button.clicked.connect(self.remove_selected)
        side_layout.addWidget(self.remove_button)
        split.addWidget(side)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)

        buttons = QDialogButtonBox()
        self.save_button = buttons.addButton(self.tr("Save marks"),
                                             QDialogButtonBox.ButtonRole.ApplyRole)
        self.save_button.clicked.connect(lambda: self.save())
        self.export_button = make_primary(buttons.addButton(
            self.tr("Export redacted copy"), QDialogButtonBox.ButtonRole.AcceptRole))
        self.export_button.clicked.connect(self.export)
        self.final = record.status in FINAL_STATUSES
        close = buttons.addButton(QDialogButtonBox.StandardButton.Close)
        close.clicked.connect(self.reject)
        layout.addWidget(buttons)

        self.stale = set(service.stale_pages(record.id))
        for mark in service.marks(record.id):
            self._add_item(mark, True, self._label(mark))
        self._show_stale()
        first = next((n for n, p in enumerate(self.pages) if p.id in self.stale), 0)
        if first:  # open on the first page to look at again
            self.page_box.setCurrentIndex(first)
        else:
            self._show_page(0)

    # ----------------------------------------------------------------- marks
    def _page_index(self, page_id: int) -> int:
        return next((n for n, p in enumerate(self.pages) if p.id == page_id), 0)

    def _describe(self, mark: Mark, text: str = "") -> str:
        kinds = {"hand": self.tr("Marked by hand"), "list": self.tr("Name on the list"),
                 "email": self.tr("E-mail address"), "phone": self.tr("Phone number"),
                 "birth_date": self.tr("Birth date"), "number": self.tr("Long number"),
                 "passport": self.tr("Passport number"),
                 "license": self.tr("Driver's licence number")}
        kind = kinds.get(mark.label, self.tr("ID number"))
        where = self.tr("page {n}").format(n=self._page_index(mark.page_id) + 1)
        return f"{kind}, {where}" + (f": {text}" if text else "")

    def _label(self, mark: Mark) -> str:
        """A saved mark's line in the list (flagged when its page was read again)."""
        text = self._describe(mark)
        if mark.uuid and mark.page_id in self.stale:
            text = self.tr("{mark} (check again)").format(mark=text)
        return text

    def _show_stale(self) -> None:
        """The note on pages read again since they were marked, and what it allows."""
        places = [n for n, p in enumerate(self.pages, 1) if p.id in self.stale]
        self.stale_bar.setVisible(bool(places))
        if places:
            self.stale_label.setText(self.tr(
                "Page(s) {pages} were read again after they were marked, and their pictures "
                "changed: the boxes may no longer cover what they were drawn over. Look at "
                "every box there, take off any that is out of place and mark that spot again, "
                "then click Boxes checked.").format(pages=", ".join(map(str, places))))
        unseen = self.stale - self.seen
        self.checked_button.setEnabled(not unseen)
        self.checked_button.setToolTip(
            self.tr("Show each of these pages first.") if unseen else "")
        self.export_button.setEnabled(self.final and not places)
        if not self.final:
            self.export_button.setToolTip(self.tr("A redacted copy is made of approved records "
                                                  "only."))
        elif places:
            self.export_button.setToolTip(self.tr("Check the boxes on the pages read again "
                                                  "first."))
        else:
            self.export_button.setToolTip("")

    def _add_item(self, mark: Mark, on: bool, label: str) -> QListWidgetItem:
        item = QListWidgetItem(label)
        item.setData(MARK_ROLE, mark)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        self.list.blockSignals(True)
        item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.list.addItem(item)
        self.list.blockSignals(False)
        return item

    def _items(self) -> list[QListWidgetItem]:
        return [self.list.item(n) for n in range(self.list.count())]

    def marks(self) -> list[Mark]:
        """The ticked marks."""
        return [i.data(MARK_ROLE) for i in self._items()
                if i.checkState() == Qt.CheckState.Checked]

    def _current_page(self) -> Page | None:
        index = self.page_box.currentIndex()
        return self.pages[index] if 0 <= index < len(self.pages) else None

    def _redraw(self) -> None:
        page = self._current_page()
        if page is None:
            return
        self.view.show_boxes([(i.data(MARK_ROLE), i.checkState() == Qt.CheckState.Checked)
                              for i in self._items() if i.data(MARK_ROLE).page_id == page.id])

    def _show_page(self, index: int) -> None:
        if not 0 <= index < len(self.pages):
            return
        page = self.pages[index]
        path = (self.ctx.services.documents.abs_path(page.display_path)
                if page.display_path else None)
        self.view.set_page(path, self.words.get(index, []))
        self._redraw()
        if page.id in self.stale and page.id not in self.seen:
            self.seen.add(page.id)
            self._show_stale()

    def _toggle_word(self, index: int) -> None:
        page = self._current_page()
        if page is None:
            return
        words = self.words.get(self.page_box.currentIndex(), [])
        word = words[index]
        for item in self._items():  # a mark over the word already: take it off
            mark: Mark = item.data(MARK_ROLE)
            left, top, width, height = mark.box
            if (mark.page_id == page.id and left <= word.left and top <= word.top
                    and left + width >= word.left + word.width
                    and top + height >= word.top + word.height):
                self.list.takeItem(self.list.row(item))
                self.changed = True
                self._redraw()
                return
        mark = Mark(page.id, box_of(words, [index]))
        self._add_item(mark, True, self._describe(mark, word.text))
        self.changed = True
        self._redraw()

    def _add_box(self, rect: QRectF) -> None:
        page = self._current_page()
        if page is None:
            return
        mark = Mark(page.id, (round(rect.left()), round(rect.top()), round(rect.width()),
                              round(rect.height())))
        self._add_item(mark, True, self._describe(mark))
        self.changed = True
        self._redraw()

    def _on_item_changed(self, _item: QListWidgetItem) -> None:
        self.changed = True
        self._redraw()

    def _go_to_mark(self, row: int) -> None:
        item = self.list.item(row)
        if item is None:
            return
        index = self._page_index(item.data(MARK_ROLE).page_id)
        if index != self.page_box.currentIndex():
            self.page_box.setCurrentIndex(index)
        left, top, width, height = item.data(MARK_ROLE).box
        self.view.ensureVisible(QRectF(left, top, width, height), 80, 80)

    def remove_selected(self) -> None:
        """Take the selected mark off."""
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)
            self.changed = True
            self._redraw()

    def find(self) -> None:
        """Add what was found (ticked) to the marks."""
        try:
            with busy():
                found = self.ctx.services.redactions.propose(self.record.id)
        except ServiceError as exc:
            show_error(self, exc)
            return
        have = {(m.page_id, m.box) for m in (i.data(MARK_ROLE) for i in self._items())}
        added = 0
        for proposal in found:
            if (proposal.mark.page_id, proposal.mark.box) in have:
                continue
            self._add_item(proposal.mark, True, self._describe(proposal.mark, proposal.text))
            added += 1
        self.changed = self.changed or bool(added)
        self._redraw()
        self.find_button.setText(self.tr("Find again ({n} found)").format(n=len(found)))

    # ----------------------------------------------------------------- saving
    def save(self, checked: Iterable[int] = ()) -> bool:
        """Keep the ticked marks with the record (unticked ones are dropped); ``checked``:
        pages whose boxes were looked at again on their new picture."""
        service = self.ctx.services.redactions
        try:
            with busy():
                saved = service.save(self.ctx.user, self.record.id, self.marks(), checked)
                self.stale = set(service.stale_pages(self.record.id))
        except ServiceError as exc:
            show_error(self, exc)
            return False
        self.list.clear()
        for mark in saved:
            self._add_item(mark, True, self._label(mark))
        self.changed = False
        self._show_stale()
        self._redraw()
        return True

    def boxes_checked(self) -> None:
        """The boxes on the pages read again were looked at: save them as they are now."""
        self.save(checked=set(self.stale))

    def export(self) -> None:
        """Save the marks, then write the redacted PDF and Word copy."""
        if not self.save():
            return
        try:
            self.result = run_with_wait(
                self, self.windowTitle(), self.tr("Making the redacted copy…"),
                lambda: self.ctx.services.exports.export_redacted(self.ctx.user,
                                                                  self.record.id))
        except (ServiceError, OSError) as exc:
            show_error(self, exc)
            return
        self.accept()
