"""Full-text search over reference numbers, titles, details and the reviewed text. Each hit
shows the words found on the scan itself; the loupe shows them larger, place by place."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractListModel,
    QEvent,
    QItemSelectionModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from app.data.models import RecordStatus, SearchHit
from app.ui.common import UiContext, glass_action, hint, page_title
from app.ui.controls import paint_status_mark
from app.ui.dialogs import make_primary
from app.ui.glass_card import GlassCard
from app.ui.loupe import LightPanel, paint_page_marks
from app.ui.messages import STATUS_COLORS, status_label
from app.ui.previews import STRIP, Found
from app.ui.slides import paint_focus
from app.ui.theme import GLASS, INK, MUTED, PAPER, RULE, semibold

Index = QModelIndex | QPersistentModelIndex
STRIP_WIDTH = 336  # the piece of scan on a hit, on screen
STRIP_HEIGHT = 60


class SearchModel(QAbstractListModel):
    """Search hits."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hits: list[SearchHit] = []

    def set_hits(self, hits: list[SearchHit]) -> None:
        """Replace the results."""
        self.beginResetModel()
        self.hits = list(hits)
        self.endResetModel()

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        """Number of hits."""
        return 0 if parent.isValid() else len(self.hits)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole):
        """A hit's words, for screen readers and for typing to find a row."""
        if not 0 <= index.row() < len(self.hits):
            return None
        hit = self.hits[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return f"{hit.record.ref_no} {hit.record.title}"
        if role == Qt.ItemDataRole.ToolTipRole:
            return " ".join(hit.snippet.split()) or None
        if role == Qt.ItemDataRole.UserRole:
            return hit
        return None


def in_text(hit: SearchHit) -> bool:
    """True when the words were found in the record's text (the search marks them there)."""
    return "[" in hit.snippet


class HitDelegate(QStyledItemDelegate):
    """One hit: the found word on the scan, then title, reference, status, date, office."""

    def __init__(self, view: SearchView) -> None:
        super().__init__(view)
        self.view = view

    def sizeHint(self, _option: QStyleOptionViewItem, _index: Index) -> QSize:
        """Every hit has the same height (the list relies on it)."""
        return QSize(STRIP_WIDTH + 240, STRIP_HEIGHT + 26)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        """Tile when chosen or under the pointer, strip of the scan, words."""
        hit: SearchHit = index.data(Qt.ItemDataRole.UserRole)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform)
        tile = QRectF(option.rect).adjusted(3, 3, -5, -3)
        if chosen or option.state & QStyle.StateFlag.State_MouseOver:
            painter.setPen(QPen(QColor(GLASS if chosen else RULE), 2 if chosen else 1))
            painter.setBrush(QColor(PAPER))
            painter.drawRoundedRect(tile, 10, 10)
        paint_focus(painter, option, tile)
        strip = QRectF(tile.left() + 10, tile.top() + 10, STRIP_WIDTH, STRIP_HEIGHT)
        self._paint_strip(painter, strip, hit, option.font)
        self._paint_words(painter, QRectF(strip.right() + 14, tile.top() + 7,
                                          tile.right() - strip.right() - 24,
                                          tile.height() - 12), hit, option.font)
        painter.restore()

    def _paint_strip(self, painter: QPainter, strip: QRectF, hit: SearchHit,
                     font: QFont) -> None:
        painter.setPen(QPen(QColor("#9AAAB3"), 1))
        painter.setBrush(QColor(PAPER))
        painter.drawRect(strip)
        found = self.view.found(hit)
        if found is None or found.strip is None or found.mark is None:
            words = " ".join(hit.snippet.split()) if found is not None and in_text(hit) else ""
            painter.setPen(QColor(MUTED))
            painter.setFont(font)
            painter.drawText(strip.adjusted(10, 4, -10, -4), int(
                Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap),
                words[:110] or (self.view.in_details if found is not None else ""))
            return
        painter.save()
        inside = strip.adjusted(1, 1, 0, 0)
        scale = max(inside.width() / STRIP.width(), inside.height() / STRIP.height())
        middle = found.mark.center()
        painter.setClipRect(inside)
        painter.translate(inside.center())
        painter.scale(scale, scale)
        half = QPointF(inside.width() / 2 / scale, inside.height() / 2 / scale)
        size = found.strip.size()
        x = min(max(middle.x(), half.x()), max(half.x(), size.width() - half.x()))
        y = min(max(middle.y(), half.y()), max(half.y(), size.height() - half.y()))
        painter.translate(-x, -y)
        painter.drawPixmap(0, 0, found.strip)
        paint_page_marks(painter, [], found.mark, scale)
        painter.restore()

    @staticmethod
    def _paint_words(painter: QPainter, space: QRectF, hit: SearchHit, font: QFont) -> None:
        record, width = hit.record, round(space.width())
        bold = semibold(font)
        big, small = QFontMetrics(bold), QFontMetrics(font)
        y = space.top() + max(0.0, (space.height() - big.height() - 2 * small.height() - 4) / 2)
        painter.setFont(bold)
        painter.setPen(QColor(INK))
        painter.drawText(QPointF(space.left(), y + big.ascent()), big.elidedText(
            record.title or record.ref_no, Qt.TextElideMode.ElideRight, width))
        y += big.height() + 2
        painter.setFont(font)
        painter.setPen(QColor(MUTED))
        line = " · ".join(t for t in (record.ref_no, record.office) if t)
        painter.drawText(QPointF(space.left(), y + small.ascent()), small.elidedText(
            line, Qt.TextElideMode.ElideRight, width))
        y += small.height() + 2
        paint_status_mark(painter, QPointF(space.left() + 6, y + small.height() / 2),
                          record.status)
        painter.setFont(bold)
        painter.setPen(QColor(STATUS_COLORS[record.status]))
        status = status_label(record.status)
        painter.drawText(QPointF(space.left() + 17, y + big.ascent()), status)
        painter.setFont(font)
        painter.setPen(QColor(MUTED))
        painter.drawText(QPointF(space.left() + 27 + big.horizontalAdvance(status),
                                 y + small.ascent()), record.doc_date or "")


class SearchView(QWidget):
    """Type words; results update as you type; open a result to review it."""

    open_requested = Signal(int)

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.in_details = self.tr("Found in the title or details")
        self.off_scan = self.tr("In the text. Its place on the scan is not known.")
        self._words = ""  # the words the hits shown were found with
        self._place = 0
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(0)
        head.addWidget(page_title(self.tr("Search")))
        head.addWidget(hint(self.tr(
            "Search the reference number, title, office, tags and the text of every record. "
            "Word beginnings are enough: \"ordin\" finds \"ordinance\".")))
        layout.addLayout(head)
        layout.addLayout(self._build_bar())
        layout.addWidget(self._build_table_top(), 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.run_search)
        ctx.previews.ready.connect(self._on_picture)
        self._show_hit()

    # ----------------------------------------------------------------- building
    def _build_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setObjectName("searchBox")
        self.query.setPlaceholderText(self.tr("Words to find"))
        self.query.setAccessibleName(self.tr("Words to find"))
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self.run_search)
        self.query.textChanged.connect(lambda _t: self._timer.start())
        self.query.installEventFilter(self)
        bar.addWidget(self.query, 1)
        self.status = QComboBox()
        self.status.setAccessibleName(self.tr("Status"))
        self.status.addItem(self.tr("Any status"), None)
        for status in RecordStatus:
            self.status.addItem(status_label(status), str(status))
        self.status.currentIndexChanged.connect(self.run_search)
        bar.addWidget(self.status)
        search = make_primary(QPushButton(self.tr("Search")))
        search.clicked.connect(self.run_search)
        bar.addWidget(search)
        return bar

    def _build_table_top(self) -> LightPanel:
        panel = LightPanel()
        row = QHBoxLayout(panel)
        row.setContentsMargins(12, 10, 6, 10)
        row.setSpacing(6)
        left = QVBoxLayout()
        self.count = QLabel()
        self.count.setObjectName("sectionTitle")
        left.addWidget(self.count)
        self.model = SearchModel(self)
        self.list = QListView()
        self.list.setObjectName("slides")
        self.list.setAccessibleName(self.tr("Records found"))
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setModel(self.model)
        self.list.setItemDelegate(HitDelegate(self))
        self.list.doubleClicked.connect(self._open_index)
        self.list.installEventFilter(self)
        self.list.selectionModel().currentChanged.connect(lambda *_: self._show_hit())
        left.addWidget(self.list, 1)
        row.addLayout(left, 1)
        self.card = GlassCard(self.ctx)
        self.previous_place = self._arrow("‹", self.tr("Previous place in this record"), -1)
        self.next_place = self._arrow("›", self.tr("Next place in this record"), 1)
        self.place_label = QLabel()
        self.place_label.setObjectName("hint")
        places = QHBoxLayout()
        places.addWidget(self.previous_place)
        places.addWidget(self.next_place)
        places.addWidget(self.place_label, 1)
        self.card.layout().insertLayout(self.card.layout().count() - 1, places)
        self.open_button = glass_action(QPushButton(self.tr("Open")))
        self.open_button.setMinimumWidth(110)
        self.open_button.clicked.connect(lambda: self._open_index(self.list.currentIndex()))
        self.card.extra.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self.card)
        return panel

    def _arrow(self, text: str, tip: str, step: int) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("round")
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.clicked.connect(lambda: self.step_place(step))
        return button

    def resizeEvent(self, event) -> None:
        """The loupe takes a third of the light table."""
        super().resizeEvent(event)
        self.card.setFixedWidth(min(480, max(280, round(self.width() * 0.33))))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Down goes from the search box into the hits; Enter on a hit opens it."""
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if watched is self.query and key == Qt.Key.Key_Down and self.model.hits:
                self.list.setFocus()
                return True
            if watched is self.list and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._open_index(self.list.currentIndex())
                return True
        return super().eventFilter(watched, event)

    # ----------------------------------------------------------------- searching
    def run_search(self) -> None:
        """Search now."""
        self._timer.stop()
        text = self.query.text().strip()
        wanted = self.status.currentData()
        chosen = self._hit()
        hits = (self.ctx.services.documents.search(text, RecordStatus(wanted) if wanted else None)
                if text else [])
        self._words = text
        self.model.set_hits(hits)
        if not text:
            self.count.setText("")
        else:
            self.count.setText(self.tr("{n} record(s) found").format(n=len(hits)) if hits
                               else self.tr("Nothing found. Try fewer or shorter words."))
        row = next((n for n, h in enumerate(hits)
                    if chosen is not None and h.record.id == chosen.record.id), 0)
        if hits:
            self.list.selectionModel().setCurrentIndex(
                self.model.index(row, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self._show_hit()

    def found(self, hit: SearchHit) -> Found | None:
        """Where the words stand in a hit (None: still being looked up)."""
        return self.ctx.previews.find(hit.record, self._words) if self._words else None

    def _hit(self) -> SearchHit | None:
        row = self.list.currentIndex().row()
        return self.model.hits[row] if 0 <= row < len(self.model.hits) else None

    def _on_picture(self, kind: str, record_id: int) -> None:
        if kind != "find" or not self.isVisible():
            return
        self.list.viewport().update()
        hit = self._hit()
        if hit is not None and hit.record.id == record_id:
            self._show_hit()

    # ----------------------------------------------------------------- the loupe
    def _show_hit(self) -> None:
        """The chosen hit under the loupe, at the first place the words stand."""
        self._place = 0
        self._show_place()

    def step_place(self, step: int) -> None:
        """Go to the next or previous place in the chosen record (around the end)."""
        hit = self._hit()
        found = self.found(hit) if hit is not None else None
        if found is not None and found.places:
            self._place = (self._place + step) % len(found.places)
            self._show_place()

    def _show_place(self) -> None:
        hit = self._hit()
        found = self.found(hit) if hit is not None else None
        places = found.places if found is not None else []
        if places:
            place = places[min(self._place, len(places) - 1)]
            self.card.show_record(hit.record, page=place.page, box=place.box)
            self.place_label.setText(self.tr("Place {n} of {total}, page {page}").format(
                n=self._place + 1, total=len(places), page=place.page + 1))
        else:
            self.card.show_record(hit.record if hit is not None else None)
            self.place_label.setText("" if found is None or hit is None
                                     else self.off_scan if in_text(hit) else self.in_details)
        for button in (self.previous_place, self.next_place):
            button.setVisible(bool(places))
            button.setEnabled(len(places) > 1)
        self.open_button.setVisible(hit is not None)

    def _open_index(self, index: QModelIndex) -> None:
        if 0 <= index.row() < len(self.model.hits):
            self.open_requested.emit(self.model.hits[index.row()].record.id)

    def focus_query(self) -> None:
        """Put the cursor in the search box."""
        self.query.setFocus()
        self.query.selectAll()
