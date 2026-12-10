"""Work queue: every record with its status, reading progress and next action."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.data.models import AiState, Record, RecordStatus
from app.services.auth_service import Permission
from app.services.errors import ServiceError
from app.services.page_service import ALLOWED as PAGE_STATUSES
from app.ui import theme
from app.ui.common import (
    UiContext,
    busy,
    confirm,
    hint,
    page_title,
    paint_status_tab,
    ruled_table,
)
from app.ui.dialogs import make_primary
from app.ui.messages import (
    STATUS_COLORS,
    local_time,
    message_for,
    show_error,
    status_label,
)

Index = QModelIndex | QPersistentModelIndex
STATUS_ROLE = Qt.ItemDataRole.UserRole + 1  # the record's status, for the row's file tab
RIGHT = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def semibold() -> QFont:
    """The table font in semibold, for status words."""
    font = QFont()
    font.setWeight(QFont.Weight.DemiBold)
    return font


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

    def set_records(self, records: list[Record]) -> None:
        """Replace the rows."""
        self.beginResetModel()
        self.records = list(records)
        self.endResetModel()

    def set_progress(self, record_id: int, done: int, total: int) -> None:
        """Update one record's reading progress."""
        self.progress[record_id] = (done, total)
        for row, record in enumerate(self.records):
            if record.id == record_id:
                col = self.COLUMNS.index("progress")
                self.dataChanged.emit(self.index(row, col), self.index(row, col))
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

    def _note(self, record: Record) -> str:
        if record.status == RecordStatus.FAILED:
            return message_for(record.error or "ocr_failed")
        if record.status == RecordStatus.RETURNED and record.status_note:
            return record.status_note
        return ""

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole):
        """Cell text, colours and tooltips."""
        record = self.record_at(index.row())
        if record is None:
            return None
        column = self.COLUMNS[index.column()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            values = {"ref": record.ref_no, "title": record.title, "type": record.doc_type,
                      "pages": str(record.page_count), "status": status_label(record.status),
                      "progress": self._progress_text(record),
                      "updated": local_time(record.updated_at), "note": self._note(record)}
            return values[column]
        if role == Qt.ItemDataRole.ForegroundRole and column == "status":
            return QColor(STATUS_COLORS[record.status])
        if role == Qt.ItemDataRole.FontRole and column == "status":
            return semibold()
        if role == Qt.ItemDataRole.TextAlignmentRole and column in self.FIGURES:
            return RIGHT
        if role == Qt.ItemDataRole.UserRole:
            return record.id
        if role == STATUS_ROLE:
            return record.status
        return None


class KeepColourDelegate(QStyledItemDelegate):
    """Cells keep their own text colour (the status colours) on the selected row; the
    status colours all pass 4.5:1 on the selection fill."""

    def initStyleOption(self, option: QStyleOptionViewItem, index: Index) -> None:
        """Selected text in the cell's own colour, when it has one."""
        super().initStyleOption(option, index)
        colour = index.data(Qt.ItemDataRole.ForegroundRole)
        if isinstance(colour, QColor) and option.state & QStyle.StateFlag.State_Selected:
            option.palette.setColor(QPalette.ColorRole.HighlightedText, colour)


class ReferenceDelegate(QStyledItemDelegate):
    """Reference cell drawn like a filed folder: a coloured status tab, then the number on a
    typed label strip. The status itself is always also written in the Status column."""

    TAB_WIDTH = 8
    GAP = 10

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        """Row background and selection as usual, then the tab and the label strip."""
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)

        rect = QRectF(option.rect).adjusted(0, 0, 0, -1)  # keep the row rule visible
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        status = index.data(STATUS_ROLE)
        if status is not None:
            tab = QRectF(rect.left(), rect.top() + 4, self.TAB_WIDTH, rect.height() - 8)
            paint_status_tab(painter, tab, status)
        if text:
            font = QFont("Consolas")
            font.setPointSizeF(opt.font.pointSizeF())
            metrics = QFontMetrics(font)
            left = rect.left() + self.TAB_WIDTH + self.GAP
            room = rect.right() - 6 - left
            height = min(rect.height() - 8, metrics.height() + 8)
            width = min(room, metrics.horizontalAdvance(text) + 16)
            strip = QRectF(left, rect.center().y() - height / 2, width, height).adjusted(
                0.5, 0.5, -0.5, -0.5)
            painter.setPen(QPen(QColor(theme.LABEL_EDGE), 1))
            painter.setBrush(QColor(theme.PAPER))
            painter.drawRect(strip)
            painter.setPen(QColor(theme.INK))
            painter.setFont(font)
            shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(width - 16))
            painter.drawText(strip.adjusted(8, 0, -8, 0),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                             shown)
        painter.restore()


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
    table.setItemDelegate(KeepColourDelegate(table))
    table.setItemDelegateForColumn(0, ReferenceDelegate(table))
    header = table.horizontalHeader()
    header.setStretchLastSection(True)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    for column, width in enumerate(widths):
        header.resizeSection(column, width)
    return table


class QueueView(QWidget):
    """All records, filterable by status; retry failed reads, open, export or delete."""

    open_requested = Signal(int)
    pages_requested = Signal(int)  # open the record and its page tools
    status_message = Signal(str)

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(self.tr("Work queue")))
        layout.addWidget(hint(self.tr("Double-click a record to check its text. Records are "
                                      "read in the background; you can keep working.")))

        bar = QHBoxLayout()
        bar.addWidget(QLabel(self.tr("Show:")))
        self.filter = QComboBox()
        self.filter.setMinimumWidth(220)
        self.filter.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.filter)
        bar.addStretch(1)
        self.activity = QLabel()
        bar.addWidget(self.activity)
        layout.addLayout(bar)

        self.model = RecordTableModel(self)
        self.table = make_record_table(self.model, (170, 270, 110, 60, 110, 120, 130))
        self.table.doubleClicked.connect(lambda _index: self.open_selected())
        self.table.selectionModel().selectionChanged.connect(self._update_buttons)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.open_button = make_primary(QPushButton(self.tr("Open")))
        self.open_button.clicked.connect(self.open_selected)
        self.retry_button = QPushButton(self.tr("Retry"))
        self.retry_button.setToolTip(self.tr("Read the selected failed records again"))
        self.retry_button.clicked.connect(self.retry_selected)
        self.pages_button = QPushButton(self.tr("Pages…"))
        self.pages_button.setToolTip(self.tr(
            "Turn, move, take out or split the pages of the selected record (a failed record "
            "too, before reading it again)"))
        self.pages_button.clicked.connect(self.pages_selected)
        self.process_button = QPushButton(self.tr("Read waiting records"))
        self.process_button.clicked.connect(self.process_waiting)
        self.delete_button = QPushButton(self.tr("Remove from list"))
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self.delete_selected)
        self.delete_button.setVisible(ctx.can(Permission.DELETE))
        refresh = QPushButton(self.tr("Refresh"))
        refresh.clicked.connect(self.refresh)
        for button in (self.open_button, self.pages_button, self.retry_button,
                       self.process_button):
            actions.addWidget(button)
        actions.addStretch(1)
        actions.addWidget(self.delete_button)
        actions.addWidget(refresh)
        layout.addLayout(actions)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(250)
        self._refresh_timer.timeout.connect(self.refresh)
        jobs = ctx.jobs
        jobs.job_started.connect(self._on_job_started)
        jobs.job_progress.connect(self.model.set_progress)
        jobs.job_finished.connect(self._on_job_finished)
        jobs.queue_changed.connect(self._update_activity)
        self._fill_filter()
        self.refresh()

    # ----------------------------------------------------------------- data
    def _fill_filter(self, counts: dict[RecordStatus, int] | None = None) -> None:
        counts = counts or self.ctx.services.documents.status_counts()
        current = self.filter.currentData()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItem(self.tr("All records ({n})").format(n=sum(counts.values())), None)
        for status in RecordStatus:
            self.filter.addItem(f"{status_label(status)} ({counts[status]})", str(status))
        index = self.filter.findData(current)
        self.filter.setCurrentIndex(max(0, index))
        self.filter.blockSignals(False)

    def show_status(self, status: RecordStatus | None) -> None:
        """Filter the list to one status (None = all)."""
        index = self.filter.findData(str(status) if status else None)
        self.filter.setCurrentIndex(max(0, index))
        self.refresh()

    def schedule_refresh(self) -> None:
        """Refresh soon (several changes in a row cause one reload)."""
        self._refresh_timer.start()

    def refresh(self) -> None:
        """Reload the records from the archive."""
        docs = self.ctx.services.documents
        selected = self.selected_ids()
        wanted = self.filter.currentData()
        self.model.set_records(docs.list_records([RecordStatus(wanted)] if wanted else None))
        self._fill_filter(docs.status_counts())
        if selected:
            for row, record in enumerate(self.model.records):
                if record.id in selected:
                    self.table.selectRow(row)
        self._update_buttons()
        self._update_activity()

    def _on_job_started(self, _record_id: int) -> None:
        self.schedule_refresh()

    def _on_job_finished(self, record_id: int, _status: str) -> None:
        self.model.progress.pop(record_id, None)
        self.schedule_refresh()

    def _update_activity(self) -> None:
        busy_count = len(self.ctx.jobs.active_ids())
        self.activity.setText(self.tr("Reading {n} record(s)…").format(n=busy_count)
                              if busy_count else "")

    def selected_records(self) -> list[Record]:
        """Records of the selected rows."""
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [r for r in (self.model.record_at(row) for row in rows) if r is not None]

    def selected_ids(self) -> set[int]:
        """Ids of the selected records."""
        return {r.id for r in self.selected_records()}

    def _update_buttons(self) -> None:
        records = self.selected_records()
        self.open_button.setEnabled(len(records) == 1)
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
        """Open the selected record in the review screen."""
        records = self.selected_records()
        if len(records) == 1:
            self.open_requested.emit(records[0].id)

    def retry_selected(self) -> None:
        """Queue failed records again."""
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
