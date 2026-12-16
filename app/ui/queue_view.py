"""Work queue: every record with its status, reading progress and next action.

Two ways to look at it, on one selection: slides on the light table, or a list. The loupe
beside them shows the record under the pointer, and goes back to the chosen one when the
pointer leaves."""

from __future__ import annotations

import contextlib

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.data.models import FINAL_STATUSES, AiState, Record, RecordStatus
from app.services.auth_service import Permission
from app.services.errors import ServiceError
from app.services.page_service import ALLOWED as PAGE_STATUSES
from app.ui import theme
from app.ui.common import (
    RowDelegate,
    UiContext,
    busy,
    confirm,
    glass_action,
    hint,
    page_title,
    paint_row_focus,
    record_note,
    ruled_table,
)
from app.ui.controls import Segments, paint_status_mark
from app.ui.glass_card import GlassCard
from app.ui.loupe import LightPanel
from app.ui.messages import (
    STATUS_COLORS,
    local_time,
    show_error,
    status_label,
)
from app.ui.slides import SlideDelegate, SlideView
from app.ui.theme import semibold
from app.ui.wrap_row import WrapRow

Index = QModelIndex | QPersistentModelIndex
STATUS_ROLE = Qt.ItemDataRole.UserRole + 1  # the record's status
RECORD_ROLE = Qt.ItemDataRole.UserRole + 2  # the record itself
AFTER_ROLE = Qt.ItemDataRole.UserRole + 3   # what follows the status in words
RIGHT = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
LIST_WIDTHS = (128, 200, 112, 58, 236, 90, 128)  # the list's columns, as in COLUMNS
TITLE_LEAST = 170  # the title gives way to the other columns no further than this
LIST_LIMIT = 2000  # records listed at once; older ones are found by status or by Search


class RecordTableModel(QAbstractTableModel):
    """Records shown in the queue and search tables."""

    COLUMNS = ("ref", "title", "type", "pages", "status", "progress", "updated", "note")
    FIGURES = ("pages", "updated")  # right-aligned, tight to the column edge

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.records: list[Record] = []
        self.progress: dict[int, tuple[int, int]] = {}
        self._headers = [self.tr("Reference no."), self.tr("Title"), self.tr("Type"),
                         self.tr("Pages"), self.tr("Status"), self.tr("Progress"),
                         self.tr("Last changed"), self.tr("Note")]

    def set_records(self, records: list[Record]) -> bool:
        """Replace the rows. When the same records are in the same order only the rows that
        changed are redrawn, so the view keeps its place. Returns True after a full reset."""
        old = self.records
        if [r.id for r in old] == [r.id for r in records]:
            self.records = list(records)
            for row, (before, after) in enumerate(zip(old, self.records, strict=True)):
                if before != after:
                    self.dataChanged.emit(self.index(row, 0),
                                          self.index(row, len(self.COLUMNS) - 1))
            return False
        self.beginResetModel()
        self.records = list(records)
        self.endResetModel()
        return True

    def set_progress(self, record_id: int, done: int, total: int) -> None:
        """Update one record's reading progress."""
        self.progress[record_id] = (done, total)
        for row, record in enumerate(self.records):
            if record.id == record_id:
                self.dataChanged.emit(self.index(row, 0),
                                      self.index(row, len(self.COLUMNS) - 1))
                break

    def record_at(self, row: int) -> Record | None:
        """Record of a row."""
        return self.records[row] if 0 <= row < len(self.records) else None

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        """Number of records."""
        return 0 if parent.isValid() else len(self.records)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        """Number of columns."""
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole):
        """Column titles."""
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self._headers[section]
        if role == Qt.ItemDataRole.TextAlignmentRole and self.COLUMNS[section] in self.FIGURES:
            return RIGHT
        return None

    def _progress_text(self, record: Record) -> str:
        if record.status == RecordStatus.PROCESSING:
            done, total = self.progress.get(record.id, (0, record.page_count))
            return self.tr("reading page {n} of {total}").format(n=min(done + 1, total),
                                                                 total=total)
        if record.status == RecordStatus.IMPORTED:
            return self.tr("waiting")
        if record.ai_state == AiState.RUNNING:
            return self.tr("correcting automatically")
        if record.ai_state == AiState.QUEUED:
            return self.tr("waiting for automatic correction")
        return ""

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole):
        """Cell text, colours and tooltips."""
        record = self.record_at(index.row())
        if record is None:
            return None
        column = self.COLUMNS[index.column()]
        if role == Qt.ItemDataRole.ToolTipRole and column == "status":
            return self._progress_text(record) or record_note(record) or None
        if role == Qt.ItemDataRole.ToolTipRole and column == "ref":
            return record_note(record) or record.ref_no
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            values = {"ref": record.ref_no, "title": record.title, "type": record.doc_type,
                      "pages": str(record.page_count), "status": status_label(record.status),
                      "progress": self._progress_text(record),
                      "updated": local_time(record.updated_at), "note": record_note(record)}
            return values[column]
        if role == Qt.ItemDataRole.ForegroundRole and column == "status":
            return QColor(STATUS_COLORS[record.status])
        if role == Qt.ItemDataRole.FontRole and column == "title":
            return semibold()
        if role == Qt.ItemDataRole.TextAlignmentRole and column in self.FIGURES:
            return RIGHT
        if role == Qt.ItemDataRole.UserRole:
            return record.id
        if role == Qt.ItemDataRole.AccessibleTextRole and column == "ref":
            return ", ".join(t for t in (record.ref_no, record.title, status_label(
                record.status), self._progress_text(record) or record_note(record)) if t)
        if role == STATUS_ROLE:
            return record.status
        if role == RECORD_ROLE:
            return record
        if role == AFTER_ROLE:
            return self._progress_text(record) or record_note(record)
        return None


class KeepColourDelegate(RowDelegate):
    """Cells keep their own text colour (the status colours) on the selected row; the
    status colours all pass 4.5:1 on the selection fill."""

    def initStyleOption(self, option: QStyleOptionViewItem, index: Index) -> None:
        """Selected text in the cell's own colour, when it has one."""
        super().initStyleOption(option, index)
        colour = index.data(Qt.ItemDataRole.ForegroundRole)
        if isinstance(colour, QColor) and option.state & QStyle.StateFlag.State_Selected:
            option.palette.setColor(QPalette.ColorRole.HighlightedText, colour)


class RecordDelegate(KeepColourDelegate):
    """List cells: a magenta edge on the chosen row, and the status as mark, words and what
    is going on (reading page 2 of 5, the reviewer's note, why it failed)."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        """The cell as usual, then the chosen row's edge; the status column its own way."""
        if index.column() == RecordTableModel.COLUMNS.index("status"):
            self._paint_status(painter, option, index)
        else:
            super().paint(painter, option, index)
        if index.column() == RecordTableModel.COLUMNS.index("status"):
            paint_row_focus(painter, option, index)
        if index.column() == 0 and option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect.adjusted(0, 0, 4 - option.rect.width(), -1),
                             QColor(theme.GLASS))

    def _paint_status(self, painter: QPainter, option: QStyleOptionViewItem,
                      index: Index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        words, opt.text = opt.text, ""
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        rect = QRectF(option.rect).adjusted(8, 0, -6, -1)
        painter.save()
        painter.setClipRect(rect)
        paint_status_mark(painter, QPointF(rect.left() + 6, rect.center().y()),
                          index.data(STATUS_ROLE))
        rect.setLeft(rect.left() + 18)
        bold = semibold(opt.font)
        painter.setFont(bold)
        painter.setPen(QColor(STATUS_COLORS[index.data(STATUS_ROLE)]))
        middle = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        used = painter.boundingRect(rect, middle, words)
        painter.drawText(rect, middle, words)
        after = index.data(AFTER_ROLE)
        rect.setLeft(used.right() + 10)
        if after and rect.width() > 30:
            painter.setFont(QFont(opt.font))
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(rect, middle, painter.fontMetrics().elidedText(
                after, Qt.TextElideMode.ElideRight, int(rect.width())))
        painter.restore()


class RecordSlides(SlideDelegate):
    """A record as a slide: the top of its first page, reference, title and status."""

    def __init__(self, ctx: UiContext) -> None:
        super().__init__()
        self.ctx = ctx

    def parts(self, index: Index) -> dict[str, object]:
        """Slide contents (the picture comes from the pictures kept, or later)."""
        record: Record = index.data(RECORD_ROLE)
        previews = self.ctx.previews
        picture = previews.slide(record)
        note = ""
        if picture is None and previews.known("slide", record):
            note = self.tr("The scan image is not available.")
        after = index.data(AFTER_ROLE) if record.status in (
            RecordStatus.PROCESSING, RecordStatus.IMPORTED) or record.correcting else ""
        return {"picture": picture, "note": note, "small": record.ref_no,
                "title": record.title, "mounted": record.status in FINAL_STATUSES,
                "status": " · ".join(t for t in (status_label(record.status), after) if t),
                "colour": STATUS_COLORS[record.status],
                "mark": lambda painter, at: paint_status_mark(painter, at, record.status)}


def make_record_table(model: QAbstractTableModel,
                      widths: tuple[int, ...] = (170, 270)) -> QTableView:
    """A read-only, row-selecting table for records; column 0 is the reference number."""
    table = QTableView()
    table.setModel(model)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().setVisible(False)
    table.setWordWrap(False)
    ruled_table(table, framed=False)
    table.setItemDelegate(RecordDelegate(table))
    table.setMouseTracking(True)
    header = table.horizontalHeader()
    header.setStretchLastSection(True)
    header.setTextElideMode(Qt.TextElideMode.ElideRight)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    for column, width in enumerate(widths):
        header.resizeSection(column, width)
    return table


class QueueView(QWidget):
    """All records, filterable by status; retry failed reads, open, export or delete."""

    open_requested = Signal(int)
    pages_requested = Signal(int)  # open the record and its page tools
    status_message = Signal(str)
    licence_refused = Signal()  # the trial or licence ended while the program was open

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._stale = False
        self._looked: int | None = None  # the record under the pointer, if it is not chosen
        self._refreshing = False
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addLayout(self._build_header())
        self.model = RecordTableModel(self)
        layout.addWidget(self._build_table_top(), 1)
        layout.addLayout(self._build_actions())

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(250)
        self._refresh_timer.timeout.connect(self._refresh_if_shown)
        jobs = ctx.jobs
        jobs.job_started.connect(self._on_job_started)
        jobs.job_progress.connect(self.model.set_progress)
        jobs.job_finished.connect(self._on_job_finished)
        jobs.queue_changed.connect(self._update_activity)
        ctx.previews.ready.connect(self._on_picture)
        self.show_as(ctx.config.queue_view)
        self._fill_filter()
        self.refresh()

    # ----------------------------------------------------------------- building
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(page_title(self.tr("Work queue")))
        words.addWidget(hint(self.tr("Move the pointer over a record to look closer. "
                                     "Double-click it to check its text.")))
        header.addLayout(words, 1)
        self.views = Segments([("slides", self.tr("Slides")), ("list", self.tr("List"))])
        self.views.changed.connect(self._on_view_chosen)
        header.addWidget(self.views)
        self.filter = QComboBox()
        self.filter.setMinimumWidth(210)
        self.filter.setAccessibleName(self.tr("Show"))
        self.filter.currentIndexChanged.connect(lambda _index: self.refresh())
        header.addWidget(self.filter)
        return header

    def _build_table_top(self) -> LightPanel:
        """The light table: slides or list at the left, the loupe at the right."""
        panel = LightPanel()
        row = QHBoxLayout(panel)
        row.setContentsMargins(10, 10, 6, 10)
        row.setSpacing(6)
        self.slides = SlideView(RecordSlides(self.ctx))
        self.slides.setModel(self.model)
        self.slides.doubleClicked.connect(lambda _index: self.open_selected())
        self.slides.looked_at.connect(self._look_at)
        self.table = make_record_table(self.model, LIST_WIDTHS)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(RecordTableModel.COLUMNS.index("title"),
                                    QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionModel(self.slides.selectionModel())
        self.table.doubleClicked.connect(lambda _index: self.open_selected())
        self.table.entered.connect(lambda index: self._look_at(index.row(), None, None))
        for name in ("progress", "note"):  # both are written after the status
            self.table.setColumnHidden(RecordTableModel.COLUMNS.index(name), True)
        for view in (self.slides, self.table):
            view.setAccessibleName(self.tr("Work queue"))
            view.viewport().installEventFilter(self)
            view.installEventFilter(self)
        selection = self.slides.selectionModel()
        selection.selectionChanged.connect(self._on_selection)
        selection.currentRowChanged.connect(self._on_selection)
        self.body = QStackedWidget()
        self.body.addWidget(self.slides)
        self.body.addWidget(self.table)
        self.empty = QLabel()
        self.empty.setObjectName("hint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.body.addWidget(self.empty)
        row.addWidget(self.body, 1)
        self.card = GlassCard(self.ctx)
        self.open_button = glass_action(QPushButton(self.tr("Open")))
        self.open_button.setMinimumWidth(110)
        self.open_button.clicked.connect(self.open_selected)
        self.card.extra.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self.card)
        return panel

    def _build_actions(self) -> WrapRow:
        actions = WrapRow()
        self.pages_button = QPushButton(self.tr("Pages…"))
        self.pages_button.setToolTip(self.tr(
            "Turn, move, take out or split the pages of the selected record (a failed record "
            "too, before reading it again)"))
        self.pages_button.clicked.connect(self.pages_selected)
        self.retry_button = QPushButton(self.tr("Retry"))
        self.retry_button.setToolTip(self.tr("Read the selected failed records again"))
        self.retry_button.clicked.connect(self.retry_selected)
        self.process_button = QPushButton(self.tr("Read waiting records"))
        self.process_button.clicked.connect(self.process_waiting)
        self.activity = QLabel()
        self.activity.setObjectName("hint")
        self.delete_button = QPushButton(self.tr("Remove from list"))
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self.delete_selected)
        self.delete_button.setVisible(self.ctx.can(Permission.DELETE))
        refresh = QPushButton(self.tr("Refresh"))
        refresh.clicked.connect(self.refresh)
        for widget in (self.pages_button, self.retry_button, self.process_button,
                       self.activity):
            actions.addWidget(widget)
        actions.add_gap()
        actions.addWidget(self.delete_button)
        actions.addWidget(refresh)
        return actions

    # ----------------------------------------------------------------- slides or list
    def show_as(self, view: str) -> None:
        """Show the records as ``slides`` or as a ``list``."""
        self.views.choose(view)
        self._fit()
        self._show_body()

    def focus_records(self) -> None:
        """Let the arrow keys and Enter work on the records."""
        self._view().setFocus()

    def _on_view_chosen(self, view: str) -> None:
        self.show_as(view)
        current = self.slides.currentIndex()
        if current.isValid():  # slides know column 0 only: a click in the list sets another
            current = self.model.index(current.row(), 0)
            self.slides.selectionModel().setCurrentIndex(
                current, QItemSelectionModel.SelectionFlag.NoUpdate)
            self._view().scrollTo(current)
        self.ctx.config.queue_view = view
        with contextlib.suppress(OSError):  # only a preference: the next start shows slides
            self.ctx.config.save()

    def _view(self) -> QAbstractItemView:
        return self.table if self.views.current() == "list" else self.slides

    def _show_body(self) -> None:
        self.body.setCurrentWidget(self._view() if self.model.records else self.empty)

    def _fit(self) -> None:
        """The loupe takes a third of the light table beside slides, a quarter beside the
        list, which needs the width for its columns."""
        share = 0.245 if self.views.current() == "list" else 0.33
        self.card.setFixedWidth(min(480, max(250, round(self.width() * share))))
        self._fit_columns(self.width() - self.card.width() - 60)

    def _fit_columns(self, room: int) -> None:
        """In a narrow window the title keeps its place: the type goes, then the status gets
        less room (it ends in "…" and the tooltip has the rest)."""
        names = RecordTableModel.COLUMNS
        others = sum(LIST_WIDTHS[names.index(n)] for n in ("ref", "pages", "updated"))
        kind, status = (LIST_WIDTHS[names.index(n)] for n in ("type", "status"))
        self.table.setColumnHidden(names.index("type"), room < others + kind + status + TITLE_LEAST)
        self.table.setColumnWidth(names.index("status"), min(status, max(
            140, room - others - TITLE_LEAST)))

    def resizeEvent(self, event) -> None:
        """Share the width out again."""
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event) -> None:
        """Catch up with what changed while another screen was shown."""
        super().showEvent(event)
        if self._stale:
            self.schedule_refresh()

    # ----------------------------------------------------------------- the loupe
    def _look_at(self, row: int, x: float | None, y: float | None) -> None:
        record = self.model.record_at(row)
        if record is None:
            return
        self._looked = record.id
        spot = None if x is None or y is None else (x, y)
        self.card.show_record(record, spot, soon=True)
        self._ring(row)

    def _ring(self, row: int | None) -> None:
        self.slides.show_ring(row, *(self.card.place_on_slide() if row is not None else ()))

    def _show_again(self) -> None:
        """After the records were read again: the one being looked at stays under the glass."""
        row = next((n for n, r in enumerate(self.model.records) if r.id == self._looked), None)
        if row is None:
            self._show_chosen()
        else:
            self.card.show_record(self.model.records[row])
            self._ring(row)

    def _show_chosen(self) -> None:
        """Back to the chosen record; without one, the first that needs a person."""
        self._looked = None
        records = self.model.records
        chosen = self.selected_records()
        record = chosen[0] if len(chosen) == 1 else None
        if chosen and record is None:
            record = self.model.record_at(self.slides.currentIndex().row())
        if record is None:
            record = next((r for r in records if r.status in (
                RecordStatus.NEEDS_REVIEW, RecordStatus.RETURNED)), records[0] if records
                else None)
        self.card.show_record(record)
        self._ring(next((n for n, r in enumerate(records) if r is record), None))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Pointer off the records: show the chosen one again. Enter opens it."""
        if event.type() == QEvent.Type.Leave and watched in (
                self.slides.viewport(), self.table.viewport()):
            if self.selected_records():
                self._show_chosen()
        elif (event.type() == QEvent.Type.KeyPress and watched in (self.slides, self.table)
              and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            self.open_selected()
            return True
        return super().eventFilter(watched, event)

    def _on_picture(self, kind: str, record_id: int) -> None:
        if kind != "slide" or not self.slides.isVisible():
            return
        for row, record in enumerate(self.model.records):
            if record.id == record_id:
                self.slides.update(self.model.index(row, 0))
                return

    # ----------------------------------------------------------------- data
    def _fill_filter(self, counts: dict[RecordStatus, int] | None = None) -> None:
        counts = counts or self.ctx.services.documents.status_counts()
        labels = [self.tr("All records ({n})").format(n=sum(counts.values()))]
        labels += [f"{status_label(status)} ({counts[status]})" for status in RecordStatus]
        if self.filter.count() == len(labels):  # keep the list open if someone is in it
            for n, label in enumerate(labels):
                self.filter.setItemText(n, label)
            return
        self.filter.blockSignals(True)
        self.filter.addItem(labels[0], None)
        for status, label in zip(RecordStatus, labels[1:], strict=True):
            self.filter.addItem(label, str(status))
        self.filter.blockSignals(False)

    def show_status(self, status: RecordStatus | None) -> None:
        """Filter the list to one status (None = all)."""
        index = self.filter.findData(str(status) if status else None)
        self.filter.blockSignals(True)  # one reload, not two
        self.filter.setCurrentIndex(max(0, index))
        self.filter.blockSignals(False)
        self.refresh()

    def schedule_refresh(self) -> None:
        """Refresh soon (several changes in a row cause one reload)."""
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _refresh_if_shown(self) -> None:
        if self.isVisible() and not self.window().isMinimized():
            self.refresh()
        else:
            self._stale = True  # read once when the screen is shown, not for every record

    def catch_up(self) -> None:
        """The window is back from the taskbar: show what changed meanwhile."""
        if self._stale and self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        """Reload the records from the archive, keeping the chosen ones and the place."""
        self._stale = False
        docs = self.ctx.services.documents
        selected = self.selected_ids()
        current = self.model.record_at(self.slides.currentIndex().row())
        places = [(v, v.verticalScrollBar().value()) for v in (self.slides, self.table)]
        wanted = self.filter.currentData()
        records = docs.list_records([RecordStatus(wanted)] if wanted else None, LIST_LIMIT)
        self._refreshing = True
        try:
            if self.model.set_records(records):
                self._select(selected, current.id if current else None)
                for view, place in places:
                    view.verticalScrollBar().setValue(place)
        finally:
            self._refreshing = False
        counts = docs.status_counts()
        self._fill_filter(counts)
        total = counts[RecordStatus(wanted)] if wanted else sum(counts.values())
        self.empty.setText(self.tr("No records have this status.") if wanted else self.tr(
            "No records yet. Import scans to start."))
        self._more = total - len(records)
        self._show_body()
        self._show_again()
        self._update_buttons()
        self._update_activity()

    def _select(self, ids: set[int], current: int | None) -> None:
        """Choose records again after the rows were replaced."""
        chosen = QItemSelection()
        last = self.model.columnCount() - 1
        model = self.slides.selectionModel()
        for row, record in enumerate(self.model.records):
            if record.id in ids:
                chosen.select(self.model.index(row, 0), self.model.index(row, last))
            if record.id == current:
                model.setCurrentIndex(self.model.index(row, 0),
                                      QItemSelectionModel.SelectionFlag.NoUpdate)
        model.select(chosen, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def _on_job_started(self, _record_id: int) -> None:
        self.schedule_refresh()

    def _on_job_finished(self, record_id: int, _status: str) -> None:
        self.model.progress.pop(record_id, None)
        self.schedule_refresh()

    def _update_activity(self) -> None:
        busy_count = len(self.ctx.jobs.active_ids())
        if busy_count:
            self.activity.setText(self.tr("Reading {n} record(s)…").format(n=busy_count))
        elif self._more > 0:
            self.activity.setText(self.tr(
                "{n} older record(s) are not listed here. Choose a status, or use Search."
            ).format(n=self._more))
        else:
            self.activity.setText("")

    _more = 0

    def selected_records(self) -> list[Record]:
        """Records of the selected rows."""
        rows = sorted({n for r in self.slides.selectionModel().selection()
                       for n in range(r.top(), r.bottom() + 1)})
        return [r for r in (self.model.record_at(row) for row in rows) if r is not None]

    def selected_ids(self) -> set[int]:
        """Ids of the selected records."""
        return {r.id for r in self.selected_records()}

    def _on_selection(self, *_changes: object) -> None:
        if self._refreshing:
            return
        self._show_chosen()
        self._update_buttons()

    def _update_buttons(self) -> None:
        records = self.selected_records()
        shown = self.card.record
        self.open_button.setEnabled(len(records) == 1 or (not records and shown is not None))
        self.pages_button.setEnabled(len(records) == 1 and records[0].status in PAGE_STATUSES
                                     and self.ctx.can(Permission.EDIT))
        self.retry_button.setEnabled(any(r.status == RecordStatus.FAILED for r in records)
                                     and self.ctx.can(Permission.IMPORT))
        self.delete_button.setEnabled(bool(records) and all(
            r.status != RecordStatus.PROCESSING for r in records))
        self.process_button.setEnabled(self.ctx.can(Permission.IMPORT))

    # ----------------------------------------------------------------- actions
    def pages_selected(self) -> None:
        """Open the selected record's page tools."""
        records = self.selected_records()
        if len(records) == 1:
            self.pages_requested.emit(records[0].id)

    def open_selected(self) -> None:
        """Open the chosen record (with none chosen, the one under the loupe)."""
        records = self.selected_records()
        if not records and self.card.record is not None:
            records = [self.card.record]
        if len(records) == 1:
            self.open_requested.emit(records[0].id)

    def _may_read(self) -> bool:
        """False, after one message, while the licence does not allow reading scans."""
        try:
            self.ctx.services.licence.check_new_work()
        except ServiceError as exc:
            self.licence_refused.emit()
            show_error(self, exc)
            return False
        return True

    def retry_selected(self) -> None:
        """Queue failed records again."""
        if not self._may_read():
            return
        ids = []
        for record in self.selected_records():
            if record.status != RecordStatus.FAILED:
                continue
            try:
                self.ctx.services.documents.retry(self.ctx.user, record.id)
                ids.append(record.id)
            except ServiceError as exc:
                show_error(self, exc)
        if ids:
            self.ctx.jobs.enqueue(ids)
            self.status_message.emit(self.tr("Reading {n} record(s) again.").format(n=len(ids)))
        self.refresh()

    def process_waiting(self) -> None:
        """Start reading every record that is waiting."""
        if not self._may_read():
            return
        added = self.ctx.jobs.enqueue_pending()
        self.status_message.emit(self.tr("Started reading {n} record(s).").format(n=added)
                                 if added else self.tr("No records are waiting to be read."))
        self.refresh()

    def delete_selected(self) -> None:
        """Hide the selected records (Administrator). Files stay in the archive folder."""
        records = self.selected_records()
        if not records or not confirm(self, self.tr("Remove from list"), self.tr(
                "Remove {n} record(s) from the list? Their files stay in the archive folder and "
                "the action is recorded in the audit log.").format(n=len(records))):
            return
        with busy():
            for record in records:
                try:
                    self.ctx.services.documents.delete_record(self.ctx.user, record.id)
                except ServiceError as exc:
                    show_error(self, exc)
                    break
        self.refresh()
