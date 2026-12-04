"""Full-text search over reference numbers, titles, details and the reviewed text."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.data.models import RecordStatus, SearchHit
from app.ui.common import UiContext, hint, page_title
from app.ui.dialogs import make_primary
from app.ui.messages import STATUS_COLORS, status_label
from app.ui.queue_view import STATUS_ROLE, make_record_table, semibold

Index = QModelIndex | QPersistentModelIndex


class SearchModel(QAbstractTableModel):
    """Search hits."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hits: list[SearchHit] = []
        self._headers = [self.tr("Reference no."), self.tr("Title"), self.tr("Status"),
                         self.tr("Document date"), self.tr("Office"), self.tr("Found in text")]

    def set_hits(self, hits: list[SearchHit]) -> None:
        """Replace the results."""
        self.beginResetModel()
        self.hits = list(hits)
        self.endResetModel()

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        """Number of hits."""
        return 0 if parent.isValid() else len(self.hits)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        """Number of columns."""
        return 0 if parent.isValid() else len(self._headers)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole):
        """Column titles."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self._headers[section]
        return None

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole):
        """Cell values."""
        if not 0 <= index.row() < len(self.hits):
            return None
        hit = self.hits[index.row()]
        record = hit.record
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            snippet = " ".join(hit.snippet.split())
            return (record.ref_no, record.title, status_label(record.status),
                    record.doc_date or "", record.office, snippet)[index.column()]
        if role == Qt.ItemDataRole.ForegroundRole and index.column() == 2:
            return QColor(STATUS_COLORS[record.status])
        if role == Qt.ItemDataRole.FontRole and index.column() == 2:
            return semibold()
        if role == STATUS_ROLE:
            return record.status
        return None


class SearchView(QWidget):
    """Type words; results update as you type; open a result to review it."""

    open_requested = Signal(int)

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(self.tr("Search")))
        layout.addWidget(hint(self.tr(
            "Search the reference number, title, office, tags and the text of every record. "
            "Word beginnings are enough: \"ordin\" finds \"ordinance\".")))
        bar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText(self.tr("Words to find"))
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self.run_search)
        self.query.textChanged.connect(lambda _t: self._timer.start())
        bar.addWidget(self.query, 1)
        self.status = QComboBox()
        self.status.addItem(self.tr("Any status"), None)
        for status in RecordStatus:
            self.status.addItem(status_label(status), str(status))
        self.status.currentIndexChanged.connect(self.run_search)
        bar.addWidget(self.status)
        search = make_primary(QPushButton(self.tr("Search")))
        search.clicked.connect(self.run_search)
        bar.addWidget(search)
        layout.addLayout(bar)
        self.count = QLabel()
        layout.addWidget(self.count)
        self.model = SearchModel(self)
        self.table = make_record_table(self.model, (170, 270, 110, 120, 170))
        self.table.doubleClicked.connect(self._open_index)
        self.table.activated.connect(self._open_index)
        layout.addWidget(self.table, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.run_search)

    def run_search(self) -> None:
        """Search now."""
        self._timer.stop()
        text = self.query.text().strip()
        wanted = self.status.currentData()
        hits = (self.ctx.services.documents.search(text, RecordStatus(wanted) if wanted else None)
                if text else [])
        self.model.set_hits(hits)
        if not text:
            self.count.setText("")
        else:
            self.count.setText(self.tr("{n} record(s) found").format(n=len(hits)) if hits
                               else self.tr("Nothing found. Try fewer or shorter words."))

    def _open_index(self, index: QModelIndex) -> None:
        if 0 <= index.row() < len(self.model.hits):
            self.open_requested.emit(self.model.hits[index.row()].record.id)

    def focus_query(self) -> None:
        """Put the cursor in the search box."""
        self.query.setFocus()
        self.query.selectAll()
