"""Redacted copy: mark what to black out, then export a copy to release.

Click a word on the page to black it out (click again to bring it back), or switch on
"Draw a box" and drag over an area (a signature, a photo). "Find" proposes ID and contact
numbers, birth dates and the names of the office's list; untick what should stay. The
marks are kept with the record. The redacted copy is made from approved records only.
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsRectItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStyleOptionGraphicsItem,
    QVBoxLayout,
    QWidget,
)

from app.data.models import FINAL_STATUSES, Page, Record
from app.engine.ocr.base import OcrWord
from app.engine.redact import box_of
from app.services.errors import ServiceError
from app.services.export_service import ExportResult
from app.services.redaction_service import Mark
from app.ui.common import UiContext, busy, hint, page_title, run_with_wait, section_title
from app.ui.dialogs import make_primary
from app.ui.loupe import LightPanel, Loupe
from app.ui.messages import show_error
from app.ui.scan_view import ScanView
from app.ui.theme import GLASS
from app.ui.wrap_row import WrapRow

MARK_ROLE = Qt.ItemDataRole.UserRole


class MarkBox(QGraphicsRectItem):
    """A black box on the page. Its border is kept inside its edge: what looks covered is."""

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem,
              widget: QWidget | None = None) -> None:
        """Only the inner half of the border."""
        painter.save()
        painter.setClipRect(self.rect())
        super().paint(painter, option, widget)
        painter.restore()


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

    def show_boxes(self, marks: list[tuple[Mark, bool]], chosen: Mark | None = None) -> None:
        """Draw marks: black when they will be blacked out, outlined when not ticked. The
        ``chosen`` one is the one under the loupe."""
        for item in self._boxes:
            self.scene().removeItem(item)
        self._boxes = []
        if self._pixmap is None:
            return
        for mark, on in marks:
            left, top, width, height = mark.box
            pen = QPen(QColor(GLASS), 7.0 if mark is chosen else 3.0)  # half of it shows
            pen.setCosmetic(True)
            item = MarkBox(QRectF(left, top, width, height))
            item.setPen(pen)
            item.setBrush(QBrush(QColor(0, 0, 0, 200)) if on else QBrush(Qt.BrushStyle.NoBrush))
            item.setZValue(3)
            self.scene().addItem(item)
            self._boxes.append(item)

    def mousePressEvent(self, event) -> None:
        """Start a box when drawing."""
        if self.drawing and event.button() == Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()
            pen = QPen(QColor(GLASS), 2, Qt.PenStyle.DashLine)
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
        self.resize(1220, 690)
        service = ctx.services.redactions
        self.pages: list[Page]
        self.words: dict[int, list[OcrWord]]
        self.pages, self.words = service.page_words(record.id)
        self.result: ExportResult | None = None
        self.changed = False
        self.final = record.status in FINAL_STATUSES
        # pages read again since they were marked: their boxes are looked at before a copy
        self.stale: set[int] = set()
        self.seen: set[int] = set()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(page_title(self.windowTitle()))
        head.addWidget(hint(self.tr(
            "Click a word to black it out, or turn on Draw a box and drag over an area. "
            "Find proposes ID and contact numbers, birth dates and the names on the office's "
            "list: untick what may stay. Everything blacked out is left out of the copy's "
            "text and burned into its page pictures; the record itself is not changed.")))
        layout.addLayout(head)
        layout.addWidget(self._build_stale_bar())
        middle = QHBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(self._build_page(), 1)
        middle.addWidget(self._build_side())
        layout.addLayout(middle, 1)
        layout.addLayout(self._build_actions())

        self.stale = set(service.stale_pages(record.id))
        for mark in service.marks(record.id):
            self._add_item(mark, True, self._label(mark))
        self._show_stale()
        first = next((n for n, p in enumerate(self.pages) if p.id in self.stale), 0)
        if first:  # open on the first page to look at again
            self.page_box.setCurrentIndex(first)
        else:
            self._show_page(0)
        self._show_count()

    # ----------------------------------------------------------------- building
    def _build_stale_bar(self) -> QWidget:
        self.stale_bar = QWidget()
        row = QHBoxLayout(self.stale_bar)
        row.setContentsMargins(0, 0, 0, 0)
        self.stale_label = QLabel()
        self.stale_label.setObjectName("warning")
        self.stale_label.setWordWrap(True)
        row.addWidget(self.stale_label, 1)
        self.checked_button = QPushButton(self.tr("Boxes checked"))
        self.checked_button.setAutoDefault(False)
        self.checked_button.clicked.connect(self.boxes_checked)
        row.addWidget(self.checked_button)
        self.stale_bar.hide()
        return self.stale_bar

    def _build_page(self) -> LightPanel:
        panel = LightPanel()
        column = QVBoxLayout(panel)
        column.setContentsMargins(10, 10, 10, 10)
        self.view = RedactView()
        self.view.setToolTip(self.tr("Ctrl and the mouse wheel make the page larger or "
                                     "smaller."))
        self.view.word_clicked.connect(self._toggle_word)
        self.view.box_drawn.connect(self._add_box)
        column.addWidget(self.view, 1)
        return panel

    def _build_side(self) -> QFrame:
        """The box under the loupe, and the list of marks."""
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(340)
        side = QVBoxLayout(card)
        side.setContentsMargins(12, 10, 12, 12)
        side.setSpacing(6)
        self.loupe = Loupe(214)
        side.addWidget(self.loupe, 0, Qt.AlignmentFlag.AlignHCenter)
        self.loupe_hint = hint(self.tr(
            "Under this box. Check that it covers the whole name or number, and nothing else."))
        self.loupe_hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(self.loupe_hint)
        self.count_label = section_title("")
        side.addWidget(self.count_label)
        self.list = QListWidget()
        self.list.setAccessibleName(self.tr("Places blacked out"))
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.currentRowChanged.connect(self._go_to_mark)
        side.addWidget(self.list, 1)
        self.remove_button = QPushButton(self.tr("Remove mark"))
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self.remove_selected)
        side.addWidget(self.remove_button, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _build_actions(self) -> WrapRow:
        row = WrapRow()
        self.page_box = QComboBox()
        for n in range(len(self.pages)):
            self.page_box.addItem(self.tr("Page {n} of {total}").format(
                n=n + 1, total=len(self.pages)))
        self.page_box.currentIndexChanged.connect(self._show_page)
        row.addWidget(self.page_box)
        self.draw_button = QPushButton(self.tr("Draw a box"))
        self.draw_button.setCheckable(True)
        self.draw_button.toggled.connect(lambda on: self.view.set_drawing(on))
        self.find_button = QPushButton(self.tr("Find ID numbers and listed names"))
        self.find_button.clicked.connect(self.find)
        close = QPushButton(self.tr("Close"))
        close.clicked.connect(self.reject)
        self.save_button = QPushButton(self.tr("Save marks"))
        self.save_button.clicked.connect(lambda: self.save())
        self.export_button = make_primary(QPushButton(self.tr("Export redacted copy")))
        self.export_button.clicked.connect(self.export)
        row.addWidget(self.draw_button)
        row.addWidget(self.find_button)
        row.add_gap()
        for button in (close, self.save_button, self.export_button):
            row.addWidget(button)
        for button in (self.draw_button, self.find_button, close, self.save_button):
            button.setAutoDefault(False)
        return row

    # ----------------------------------------------------------------- the loupe
    def _chosen(self) -> Mark | None:
        item = self.list.currentItem()
        return item.data(MARK_ROLE) if item is not None else None

    def _show_count(self) -> None:
        """How many places will be blacked out, and the chosen one under the loupe."""
        self.count_label.setText(self.tr("{n} place(s) blacked out").format(
            n=len(self.marks())))
        self.remove_button.setEnabled(self.list.currentRow() >= 0)
        mark, page = self._chosen(), self._current_page()
        picture = self.view.page_pixmap()
        if mark is None or page is None or mark.page_id != page.id or picture is None:
            self.loupe.clear(self.tr("Choose a mark to look under it."))
            self.loupe_hint.setVisible(False)
            return
        left, top, width, height = mark.box
        self.loupe.set_picture(picture, min(2.0, 1.5 * self.loupe.glass_radius()
                                            / max(1, width, height)))
        self.loupe.set_cover(QRectF(left, top, width, height))
        self.loupe.look_at(left + width / 2, top + height / 2)
        self.loupe_hint.setVisible(True)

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
        current = self.list.currentItem()
        chosen = None
        marks = []
        for item in self._items():
            mark = item.data(MARK_ROLE)
            if mark.page_id == page.id:
                marks.append((mark, item.checkState() == Qt.CheckState.Checked))
                chosen = mark if item is current else chosen
        self.view.show_boxes(marks, chosen)
        self._show_count()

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
                self._take(self.list.row(item))
                return
        mark = Mark(page.id, box_of(words, [index]))
        self.changed = True
        self._choose(self._add_item(mark, True, self._describe(mark, word.text)))

    def _add_box(self, rect: QRectF) -> None:
        page = self._current_page()
        if page is None:
            return
        mark = Mark(page.id, (round(rect.left()), round(rect.top()), round(rect.width()),
                              round(rect.height())))
        self.changed = True
        self._choose(self._add_item(mark, True, self._describe(mark)))

    def _choose(self, item: QListWidgetItem) -> None:
        """Put a new mark under the loupe (the page stays where it is)."""
        self.list.blockSignals(True)
        self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self._redraw()

    def _on_item_changed(self, _item: QListWidgetItem) -> None:
        self.changed = True
        self._redraw()

    def _go_to_mark(self, row: int) -> None:
        item = self.list.item(row)
        if item is None:
            self._redraw()
            return
        index = self._page_index(item.data(MARK_ROLE).page_id)
        if index != self.page_box.currentIndex():
            self.page_box.setCurrentIndex(index)
        left, top, width, height = item.data(MARK_ROLE).box
        self.view.ensureVisible(QRectF(left, top, width, height), 80, 80)
        self._redraw()

    def remove_selected(self) -> None:
        """Take the selected mark off."""
        row = self.list.currentRow()
        if row >= 0:
            self._take(row, then_next=True)

    def _take(self, row: int, then_next: bool = False) -> None:
        """Take a mark off; the page stays where it is. ``then_next``: the mark beside it in
        the list is chosen, if it is on this page."""
        page = self._current_page()
        self.list.blockSignals(True)
        self.list.takeItem(row)
        chosen = self._chosen()
        if not then_next or chosen is None or page is None or chosen.page_id != page.id:
            self.list.setCurrentRow(-1)
        self.list.blockSignals(False)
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
    def reject(self) -> None:
        """Close, Esc or the window's X: ask about marks that were not saved."""
        if self.changed:
            answer = QMessageBox.question(
                self, self.tr("Marks not saved"), self.tr("Save the marks on this record first?"),
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
            if answer == QMessageBox.StandardButton.Cancel \
                    or (answer == QMessageBox.StandardButton.Save and not self.save()):
                return
        super().reject()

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
