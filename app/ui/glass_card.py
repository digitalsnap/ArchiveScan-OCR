"""The glass beside the light table: one record's page under the loupe, its name and status,
and the action on it."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.data.models import Record, RecordStatus
from app.ui.common import StatusLabel, UiContext, record_note, set_badge
from app.ui.loupe import Loupe
from app.ui.previews import SLIDE, Glass, stamp

SEEN = 0.44         # share of the page's width the glass shows
NOTE_LINES = 5
LATE_MS = 250       # the page before stays under the glass no longer than this
WAIT_MS = 70        # the pointer rests this long before a page is read for the loupe
TITLE_SPOT = (0.5, 0.45)  # where a letter's heading usually is on a slide


class GlassCard(QWidget):
    """Loupe, title, details and status of one record. ``extra`` takes a screen's own
    controls (the Open button, the places found)."""

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.record: Record | None = None
        self.page = 0
        self._spot: tuple[float, float] | None = TITLE_SPOT  # on the slide, 0 to 1
        self._box: tuple[int, int, int, int] | None = None   # or a word on the page
        self._glass: Glass | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 8)
        layout.setSpacing(4)
        self.loupe = Loupe()
        layout.addWidget(self.loupe, 1)
        self.title = QLabel()
        self.title.setObjectName("glassTitle")
        self.title.setWordWrap(True)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.title)
        self.details = QLabel()
        self.details.setObjectName("hint")
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.details)
        self.note = QLabel()  # why it failed, what the reviewer asked for
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setMaximumHeight(NOTE_LINES * self.note.fontMetrics().lineSpacing() + 4)
        self.note.hide()
        row = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(0)
        self.status = StatusLabel()
        words.addWidget(self.status)
        self.to_check = QLabel()
        self.to_check.setObjectName("toCheck")
        words.addWidget(self.to_check)
        row.addLayout(words, 1)
        self.extra = QHBoxLayout()
        row.addLayout(self.extra)
        layout.addWidget(self.note)
        layout.addLayout(row)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(WAIT_MS)
        self._timer.timeout.connect(self._load)
        self._late = QTimer(self)  # a page that takes long: the one before it goes away
        self._late.setSingleShot(True)
        self._late.setInterval(LATE_MS)
        self._late.timeout.connect(self._clear_old)
        ctx.previews.ready.connect(self._on_ready)

    # ----------------------------------------------------------------- what is shown
    def show_record(self, record: Record | None, spot: tuple[float, float] | None = None,
                    page: int = 0, box: tuple[int, int, int, int] | None = None,
                    soon: bool = False) -> None:
        """Put a record under the glass: at ``spot`` on its slide (0 to 1 each way), or on
        the word at ``box`` (page pixels). ``soon``: the pointer is passing, read the page
        only when it rests."""
        same = (record is not None and self.record is not None
                and record.id == self.record.id and page == self.page)
        changed = not same or stamp(record) != stamp(self.record)
        self.record, self.page, self._box = record, page, box
        self._spot = None if box else spot or (self._spot if same else None) or TITLE_SPOT
        if record is None:
            self._glass = None
            self._timer.stop()
            self.loupe.clear(self.tr("Nothing here yet."))
            for label in (self.title, self.details, self.status, self.to_check, self.note):
                label.hide()
            return
        if changed:
            self._describe(record)
        if same and self._glass is not None and not changed:
            self._aim(glide=False)
            return
        if not same:
            self._glass = None
        self._timer.start(WAIT_MS if soon else 0)

    def _describe(self, record: Record) -> None:
        self.title.setText(record.title or record.ref_no)
        pages = self.tr("{n} page(s)").format(n=record.page_count)
        self.details.setText(" · ".join(
            t for t in (record.ref_no, record.doc_type or record.office, pages) if t))
        set_badge(self.status, record.status)
        for label in (self.title, self.details, self.status):
            label.show()
        self.to_check.setText("")
        self.to_check.hide()
        note = record_note(record)
        self.note.setText(note)
        self.note.setToolTip(note)
        self.note.setVisible(bool(note))

    def _clear_old(self) -> None:
        if self._glass is None:
            self.loupe.clear("")

    def _load(self) -> None:
        """Take the page from the pictures kept, or ask for it."""
        record = self.record
        if record is None:
            return
        previews = self.ctx.previews
        glass = previews.glass(record, self.page)
        if glass is not None:
            self._show(glass)
        elif previews.known("glass", record, str(self.page)):
            self.loupe.clear(self.tr("The scan image is not available."))
        elif self._glass is None:
            self._late.start()

    def _on_ready(self, kind: str, record_id: int) -> None:
        if kind == "glass" and self.record is not None and self.record.id == record_id \
                and self.isVisible():
            self._load()

    def _show(self, glass: Glass) -> None:
        if glass is self._glass:
            return
        first = self.loupe.picture() is None
        self._glass = glass
        self.loupe.set_picture(glass.pixmap, self._zoom(glass))
        self._aim(glide=not first and self._box is None)
        record = self.record
        if record is not None and glass.to_check and record.status in (
                RecordStatus.NEEDS_REVIEW, RecordStatus.RETURNED):
            self.to_check.setText(self.tr("{n} word(s) to check").format(n=glass.to_check))
            self.to_check.show()

    def _zoom(self, glass: Glass) -> float:
        share = 0.3 if self._box else SEEN
        return 2 * self.loupe.glass_radius() / (share * max(1, glass.pixmap.width()))

    def _aim(self, glide: bool) -> None:
        glass = self._glass
        if glass is None:
            return
        self.loupe.zoom = self._zoom(glass)
        if self._box is not None:
            mark = glass.rect(self._box)
            self.loupe.set_marks([], mark)
            self.loupe.look_at(mark.center().x(), mark.center().y(), glide)
            return
        self.loupe.set_marks(glass.weak, None)
        x, y = self._spot or TITLE_SPOT
        width = glass.pixmap.width()
        self.loupe.look_at(x * width, y * width * SLIDE.height() / SLIDE.width(), glide)

    def place_on_slide(self) -> tuple[float, float]:
        """Where the loupe looks, as a place on the slide (0 to 1 each way)."""
        return self._spot or TITLE_SPOT

    def mark_rect(self) -> QRectF | None:
        """The word outlined under the glass."""
        glass = self._glass
        return glass.rect(self._box) if glass is not None and self._box else None

    def resizeEvent(self, event) -> None:
        """Keep the same share of the page under the glass."""
        super().resizeEvent(event)
        self._aim(glide=False)

    def showEvent(self, event) -> None:
        """A page may have been read while another screen was shown."""
        super().showEvent(event)
        if self.record is not None and self._glass is None:
            self._timer.start(0)

    def hideEvent(self, event) -> None:
        """Let the page picture go while another screen is shown (it is read again, or
        taken from the pictures kept, when this one comes back)."""
        super().hideEvent(event)
        self._glass = None
        self.loupe.set_picture(None)
