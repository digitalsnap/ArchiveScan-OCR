"""Review screen: the scan on the left, the editable text on the right (or, on its Mirror copy
tab, how the Word and PDF copy will look), workflow buttons below."""

from __future__ import annotations

import dataclasses
import datetime as dt
import logging
import sqlite3
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.models import (
    EDITABLE_STATUSES,
    FINAL_STATUSES,
    HAS_TEXT_STATUSES,
    AiState,
    Page,
    Record,
    RecordStatus,
)
from app.engine import imageio
from app.engine.document import EditableDocument
from app.engine.exporters.doc_converter import DocConversionError
from app.engine.ocr.base import OcrWord
from app.services.auth_service import Permission
from app.services.checking_service import ActiveTime
from app.services.errors import ServiceError, ValidationError
from app.services.export_service import ExportResult
from app.services.page_service import ALLOWED as PAGE_STATUSES
from app.services.page_service import PageEdit
from app.ui.common import (
    StatusLabel,
    UiContext,
    busy,
    confirm,
    hint,
    open_folder,
    page_title,
    run_with_wait,
    set_badge,
)
from app.ui.dialogs import ExportDialog, NoteDialog, make_primary
from app.ui.document_editor import DocumentEditor
from app.ui.messages import local_time, message_for, show_error
from app.ui.metadata_form import MetadataForm
from app.ui.pages_dialog import PagesDialog
from app.ui.redact_dialog import RedactDialog
from app.ui.scan_view import ScanView

log = logging.getLogger(__name__)
MIRROR_CACHE = 3  # mirror pictures kept (each is the size of a page picture)
MirrorKey = tuple[int, int, int]  # record id, page index, text changes seen


class _MirrorReady(QObject):
    """Hands a mirror picture made on a worker thread to the review screen."""

    done = Signal(object, object, object)  # key, RGB picture or None, error or None


def parse_ref(ref: str) -> tuple[int, int] | None:
    """'2:15' -> (2, 15)."""
    page, _, index = ref.partition(":")
    if page.isdigit() and index.isdigit():
        return int(page), int(index)
    return None


class ReviewEditor(QWidget):
    """Check and correct the OCR text of one record."""

    record_changed = Signal(int)
    status_message = Signal(str)

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.record: Record | None = None
        self.pages: list[Page] = []
        self.words: list[list[OcrWord]] = []
        self.version_no = 0
        self.current_page = 0
        # the Mirror copy tab: made on a worker thread, one at a time, the last few kept
        self._text_changes = 0
        self._mirror_key: MirrorKey | None = None  # shown, or wanted next
        self._mirror_document: EditableDocument | None = None  # the text for that key
        self._mirror_busy = False
        self._mirror_cache: dict[MirrorKey, object] = {}
        self._mirror_ready = _MirrorReady()  # no parent: it outlives a worker still running
        self._mirror_ready.done.connect(self._mirror_made, Qt.ConnectionType.QueuedConnection)
        # checking time: counted while the person works on a record they can change
        self._checking = ActiveTime()
        self._checking_record: int | None = None
        self._checking_since: dt.datetime | None = None

        self.stack = QStackedWidget()
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addWidget(page_title(self.tr("Review")))
        empty_layout.addWidget(hint(self.tr("Open a record from the Queue or from Search to "
                                            "check its text here.")))
        empty_layout.addStretch(1)
        self.stack.addWidget(empty)
        self.content = self._build_content()
        self.stack.addWidget(self.content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

        QShortcut(QKeySequence.StandardKey.Save, self, activated=self.save_draft)
        QShortcut(QKeySequence(Qt.Key.Key_F3), self, activated=self.next_weak)
        QShortcut(QKeySequence(Qt.Key.Key_F4), self, activated=self.mark_checked)
        QShortcut(QKeySequence(Qt.Key.Key_F6), self, activated=self.next_change)
        QShortcut(QKeySequence(Qt.Modifier.SHIFT | Qt.Key.Key_F6), self,
                  activated=self.previous_change)

    # ----------------------------------------------------------------- layout
    def _build_content(self) -> QWidget:
        content = QWidget()
        outer = QVBoxLayout(content)
        header = QHBoxLayout()
        self.title = page_title("")
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.badge = StatusLabel()
        header.addWidget(self.title, 1)
        header.addWidget(self.badge)
        outer.addLayout(header)
        self.info = hint("")
        outer.addWidget(self.info)
        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.hide()
        outer.addWidget(self.banner)
        self.blank_bar = QWidget()
        blank_layout = QHBoxLayout(self.blank_bar)
        blank_layout.setContentsMargins(0, 0, 0, 0)
        self.blank_label = QLabel()
        self.blank_label.setObjectName("hint")
        self.blank_label.setWordWrap(True)
        self.remove_blank_button = QPushButton(self.tr("Remove blank pages"))
        self.remove_blank_button.clicked.connect(self.remove_blank_pages)
        self.read_blank_button = QPushButton(self.tr("Read them anyway"))
        self.read_blank_button.clicked.connect(self.read_blank_pages)
        blank_layout.addWidget(self.blank_label, 1)
        blank_layout.addWidget(self.remove_blank_button)
        blank_layout.addWidget(self.read_blank_button)
        self.blank_bar.hide()
        outer.addWidget(self.blank_bar)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_scan_side())
        splitter.addWidget(self._build_text_side())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)
        outer.addLayout(self._build_actions())
        return content

    def _tool(self, text: str, tip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setToolTip(tip)
        button.setAutoRaise(False)
        button.clicked.connect(slot)
        return button

    def _build_scan_side(self) -> QWidget:
        side = QWidget()
        layout = QVBoxLayout(side)
        layout.setContentsMargins(0, 0, 4, 0)
        bar = QHBoxLayout()
        self.page_box = QComboBox()
        self.page_box.currentIndexChanged.connect(self._show_page)
        bar.addWidget(self.page_box)
        self.pages_button = QPushButton(self.tr("Pages…"))
        self.pages_button.setToolTip(self.tr("Turn, move, take out or split pages"))
        self.pages_button.clicked.connect(self.edit_pages)
        bar.addWidget(self.pages_button)
        bar.addStretch(1)
        self.scan = ScanView()
        bar.addWidget(self._tool("−", self.tr("Zoom out (Ctrl + mouse wheel)"),
                                 self.scan.zoom_out))
        bar.addWidget(self._tool("+", self.tr("Zoom in (Ctrl + mouse wheel)"), self.scan.zoom_in))
        bar.addWidget(self._tool(self.tr("Fit"), self.tr("Show the whole page"),
                                 self.scan.fit_to_window))
        bar.addWidget(self._tool("100%", self.tr("Actual size"), self.scan.actual_size))
        layout.addLayout(bar)
        layout.addWidget(self.scan, 1)
        self.scan.word_clicked.connect(self._on_scan_word)
        return side

    def _build_text_side(self) -> QWidget:
        side = QWidget()
        layout = QVBoxLayout(side)
        layout.setContentsMargins(4, 0, 0, 0)
        bar = QHBoxLayout()
        self.weak_label = QLabel()
        bar.addWidget(self.weak_label, 1)
        self.next_weak_button = QPushButton(self.tr("Next word to check (F3)"))
        self.next_weak_button.clicked.connect(self.next_weak)
        self.checked_button = QPushButton(self.tr("Mark as checked (F4)"))
        self.checked_button.clicked.connect(self.mark_checked)
        bar.addWidget(self.next_weak_button)
        bar.addWidget(self.checked_button)
        layout.addLayout(bar)
        self.changes_bar = QWidget()
        changes = QHBoxLayout(self.changes_bar)
        changes.setContentsMargins(0, 0, 0, 0)
        self.changes_label = QLabel()
        self.changes_label.setToolTip(self.tr(
            "Words automatic correction changed are shaded purple with a dotted line. Point "
            "at one to see what the scan was read as. Change any word that is still wrong "
            "before you approve."))
        changes.addWidget(self.changes_label, 1)
        self.previous_change_button = QPushButton(self.tr("Previous change"))
        self.previous_change_button.clicked.connect(lambda: self.previous_change())
        self.next_change_button = QPushButton(self.tr("Next change (F6)"))
        self.next_change_button.clicked.connect(lambda: self.next_change())
        changes.addWidget(self.previous_change_button)
        changes.addWidget(self.next_change_button)
        self.changes_bar.hide()
        layout.addWidget(self.changes_bar)
        self.editor = DocumentEditor()
        self.editor.word_activated.connect(self._on_text_word)
        self.editor.document().modificationChanged.connect(self._update_title_dirty)
        self.editor.document().contentsChanged.connect(self._text_changed)
        self.text_tabs = QTabWidget()
        self.text_tabs.addTab(self.editor, self.tr("Text"))
        self.mirror_side = QWidget()
        mirror_layout = QVBoxLayout(self.mirror_side)
        mirror_layout.setContentsMargins(0, 4, 0, 0)
        mirror_layout.addWidget(hint(self.tr(
            "How the Word and PDF copy will look: logos, photos and boxes copied from the "
            "scan, the text laid over them where it is printed. Words still to check are "
            "shaded; click a word to fix it in the text.")))
        self.mirror_view = ScanView()
        self.mirror_view.word_clicked.connect(self._on_mirror_word)
        mirror_layout.addWidget(self.mirror_view, 1)
        self.text_tabs.addTab(self.mirror_side, self.tr("Mirror copy"))
        self.text_tabs.currentChanged.connect(lambda _index: self._refresh_mirror())
        layout.addWidget(self.text_tabs, 1)

        self.details_box = QGroupBox(self.tr("Record details"))
        self.details_box.setCheckable(True)
        self.details_box.setChecked(False)
        details_layout = QVBoxLayout(self.details_box)
        docs = self.ctx.services.documents
        self.details = MetadataForm({"doc_type": docs.known_values("doc_type"),
                                     "office": docs.known_values("office")}, auto_ref=False)
        details_layout.addWidget(self.details)
        self.save_details_button = QPushButton(self.tr("Save details"))
        self.save_details_button.clicked.connect(self.save_details)
        details_layout.addWidget(self.save_details_button, 0, Qt.AlignmentFlag.AlignRight)
        self.details_box.setFlat(True)  # a plain rule while closed, a box while open
        self.details_box.toggled.connect(lambda shown: self.details_box.setFlat(not shown))
        self.details_box.toggled.connect(self.details.setVisible)
        self.details_box.toggled.connect(self.save_details_button.setVisible)
        self.details.setVisible(False)
        self.save_details_button.setVisible(False)
        layout.addWidget(self.details_box)
        return side

    def _build_actions(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        self.save_button = QPushButton(self.tr("Save draft"))
        self.save_button.setToolTip("Ctrl+S")
        self.save_button.clicked.connect(self.save_draft)
        self.submit_button = QPushButton(self.tr("Submit for review"))
        self.submit_button.clicked.connect(self.submit)
        self.approve_button = make_primary(QPushButton(self.tr("Approve")))
        self.approve_button.clicked.connect(self.approve)
        self.return_button = QPushButton(self.tr("Return with note"))
        self.return_button.clicked.connect(self.return_record)
        self.reopen_button = QPushButton(self.tr("Reopen"))
        self.reopen_button.clicked.connect(self.reopen)
        self.export_button = QPushButton(self.tr("Export…"))
        self.export_button.clicked.connect(self.export)
        self.redact_button = QPushButton(self.tr("Redacted copy…"))
        self.redact_button.setToolTip(self.tr(
            "Black out names, ID numbers and other details, then export a copy to release"))
        self.redact_button.clicked.connect(self.redacted_copy)
        self.folder_button = QPushButton(self.tr("Open folder"))
        self.folder_button.clicked.connect(self.open_record_folder)
        for button in (self.save_button, self.submit_button):
            bar.addWidget(button)
        bar.addStretch(1)
        for button in (self.return_button, self.approve_button, self.reopen_button,
                       self.export_button, self.redact_button, self.folder_button):
            bar.addWidget(button)
        return bar

    # ----------------------------------------------------------------- loading
    def open_record(self, record_id: int) -> bool:
        """Show a record (asks to save unsaved changes to another record first)."""
        if self.record and self.record.id != record_id and not self.maybe_save():
            return False
        try:
            with busy():
                self._load(record_id)
        except ServiceError as exc:
            show_error(self, exc)
            return False
        return True

    def reload(self) -> None:
        """Re-read the open record from the archive (unsaved edits are dropped)."""
        if self.record:
            try:
                self._load(self.record.id)
            except ServiceError:
                self.close_record()

    def close_record(self) -> None:
        """Back to the empty state."""
        self.finish_timing()
        self.record = None
        self.pages, self.words = [], []
        self.editor.load(EditableDocument(), {})
        self.scan.clear_page()
        self._mirror_key = None
        self.mirror_view.clear_page()
        self.stack.setCurrentIndex(0)

    def _load(self, record_id: int) -> None:
        if self._checking_record not in (None, record_id):
            self.finish_timing()
        docs = self.ctx.services.documents
        record = docs.get_record(record_id)
        pages = docs.pages(record_id)
        words = []
        for page in pages:
            ocr = docs.latest_ocr(page.id)
            words.append(ocr.words if ocr else [])
        version = docs.current_version(record_id)
        self.record, self.pages, self.words = record, pages, words
        self.version_no = version.version_no if version else 0
        ocr_text = {f"{p}:{i}": w.text for p, page_words in enumerate(words)
                    for i, w in enumerate(page_words)}
        self.editor.load(version.content if version else EditableDocument(), ocr_text,
                         image_root=docs.record_path(record))
        self.editor.setPlaceholderText(self._placeholder(record))
        self.page_box.blockSignals(True)
        self.page_box.clear()
        for n, page in enumerate(pages, 1):
            label = self.tr("Page {n} of {total}").format(n=n, total=len(pages))
            if page.blank and not page.needs_read:
                label += " " + self.tr("(blank)")
            self.page_box.addItem(label)
        self.page_box.blockSignals(False)
        self.current_page = 0
        self._show_page(0)
        self.details.set_record(record)
        self._update_state()
        self.stack.setCurrentWidget(self.content)

    def _placeholder(self, record: Record) -> str:
        if record.status == RecordStatus.FAILED:
            return self.tr("The text could not be read. Use Retry in the Queue.")
        if record.status in (RecordStatus.IMPORTED, RecordStatus.PROCESSING):
            return self.tr("The text appears here when reading is finished.")
        return ""

    def _show_page(self, index: int) -> None:
        if not 0 <= index < len(self.pages):
            self.scan.clear_page()
            return
        self.current_page = index
        page = self.pages[index]
        if page.display_path is None:
            self.scan.clear_page(self.tr("This page has not been read yet."))
        else:
            self.scan.set_page(self.ctx.services.documents.abs_path(page.display_path),
                               self.words[index], self._weak_on(index))
        self._refresh_mirror()

    def _weak_on(self, index: int) -> set[int]:
        """Indexes of the words on page ``index`` that still need checking."""
        prefix = f"{index}:"
        return {int(ref[len(prefix):]) for ref in self.editor.weak_refs()
                if ref.startswith(prefix)}

    # ----------------------------------------------------------------- mirror tab
    def _text_changed(self) -> None:
        self._text_changes += 1

    def _refresh_mirror(self) -> None:
        """When the Mirror copy tab is open, show the mirror of the page shown, making it
        in the background first if the page or the text changed since."""
        if self.text_tabs.currentWidget() is not self.mirror_side:
            return
        if not self.record or not 0 <= self.current_page < len(self.pages):
            self.mirror_view.clear_page()
            return
        key = (self.record.id, self.current_page, self._text_changes)
        if key == self._mirror_key:
            return  # shown already, or being made
        self._mirror_key = key
        if key in self._mirror_cache:
            self._show_mirror(key, self._mirror_cache[key])
            return
        if not self.ctx.services.exports.can_mirror(self.record.id):
            self.mirror_view.clear_page(message_for("mirror_unavailable"))
            return
        self._mirror_document = self.editor.to_document()  # as it is now, saved or not
        self.mirror_view.clear_page(self.tr("Making the mirror copy of page {n}…").format(
            n=self.current_page + 1))
        if not self._mirror_busy:
            self._make_mirror(key, self._mirror_document)

    def _make_mirror(self, key: MirrorKey, document: EditableDocument) -> None:
        record_id, page, _changes = key
        exports, ready = self.ctx.services.exports, self._mirror_ready
        self._mirror_busy = True

        def work() -> None:  # on a worker thread: never touches widgets
            try:
                picture = exports.mirror_preview(record_id, page, document)
            except Exception as exc:  # handed to the GUI thread, shown on the tab
                ready.done.emit(key, None, exc)
            else:
                ready.done.emit(key, picture, None)

        threading.Thread(target=work, name="mirror-preview", daemon=True).start()

    def _mirror_made(self, key: MirrorKey, picture: object, error: object) -> None:
        self._mirror_busy = False
        if picture is not None:
            self._mirror_cache[key] = picture
            while len(self._mirror_cache) > MIRROR_CACHE:
                self._mirror_cache.pop(next(iter(self._mirror_cache)))
        wanted = self._mirror_key
        if wanted is not None and wanted != key:  # the page or the text changed meanwhile
            if wanted not in self._mirror_cache and self._mirror_document is not None:
                self._make_mirror(wanted, self._mirror_document)
            return
        if wanted is None:
            return
        if picture is not None:
            self._show_mirror(key, picture)
            return
        if isinstance(error, ServiceError):
            self.mirror_view.clear_page(message_for(error.code, **error.params))
        else:
            log.error("mirror preview failed: %s", type(error).__name__)
            self.mirror_view.clear_page(self.tr(
                "The mirror copy of this page could not be made. The scan and the text are "
                "not affected."))
        self._mirror_key = None  # try again next time the tab is opened

    def _show_mirror(self, key: MirrorKey, picture: object) -> None:
        _record_id, page, _changes = key
        if 0 <= page < len(self.words):
            self.mirror_view.set_picture(picture, self.words[page], self._weak_on(page))

    def _on_mirror_word(self, index: int) -> None:
        """A word clicked on the mirror: show it in the text, to be fixed there."""
        self.text_tabs.setCurrentWidget(self.editor)
        self._on_scan_word(index)
        self.scan.highlight_word(index)

    def _update_title_dirty(self, dirty: bool) -> None:
        if self.record:
            mark = " *" if dirty else ""
            self.title.setText(f"{self.record.ref_no}{mark}"
                               + (f" — {self.record.title}" if self.record.title else ""))

    def _update_state(self) -> None:
        record = self.record
        if record is None:
            return
        status = record.status
        can = self.ctx.can
        editable = status in EDITABLE_STATUSES and can(Permission.EDIT)
        self.editor.setReadOnly(not editable)
        self._update_title_dirty(self.editor.is_dirty())
        set_badge(self.badge, status)
        self.info.setText(self.tr("{pages} page(s) · text version {version} · last changed {when}")
                          .format(pages=len(self.pages), version=self.version_no,
                                  when=local_time(record.updated_at)))
        self._update_banner(record)
        blank = [n for n, p in enumerate(self.pages, 1) if p.blank and not p.needs_read]
        self.blank_bar.setVisible(bool(blank) and editable)
        if blank:
            self.blank_label.setText(self.tr(
                "Page(s) {pages} look blank and were not read.").format(
                pages=", ".join(map(str, blank))))
        self.pages_button.setEnabled(status in PAGE_STATUSES and can(Permission.EDIT))
        weak = self.editor.weak_count()
        self.weak_label.setText(self.tr("{n} word(s) to check").format(n=weak) if weak
                                else self.tr("No words left to check"))
        self.next_weak_button.setEnabled(weak > 0)
        self.checked_button.setEnabled(editable and weak > 0)
        changed = self.editor.ai_count()
        self.changes_label.setText(self.tr("{n} word(s) changed automatically").format(n=changed))
        self.changes_bar.setVisible(changed > 0)
        self.save_button.setEnabled(editable)
        self.submit_button.setEnabled(status in EDITABLE_STATUSES and can(Permission.SUBMIT))
        review = status == RecordStatus.NEEDS_REVIEW and can(Permission.APPROVE)
        self.approve_button.setEnabled(review)
        self.return_button.setEnabled(review)
        self.reopen_button.setEnabled(status in FINAL_STATUSES and can(Permission.REOPEN))
        self.export_button.setEnabled(status in HAS_TEXT_STATUSES and can(Permission.EXPORT))
        self.redact_button.setEnabled(status in HAS_TEXT_STATUSES and can(Permission.EXPORT)
                                      and bool(self.pages)
                                      and all(p.display_path for p in self.pages))
        final_needs_reviewer = status in FINAL_STATUSES and not can(Permission.APPROVE)
        details_ok = status != RecordStatus.PROCESSING and can(Permission.EDIT) \
            and not final_needs_reviewer
        self.details.set_read_only(not details_ok)
        self.save_details_button.setEnabled(details_ok)

    def _update_banner(self, record: Record) -> None:
        text, style = "", "warning"
        if record.status == RecordStatus.RETURNED and record.status_note:
            text, style = self.tr("Returned by the reviewer: {note}").format(
                note=record.status_note), "note"
        elif record.status == RecordStatus.FAILED:
            text, style = message_for(record.error or "ocr_failed"), "note"
        elif record.status in FINAL_STATUSES:
            text, style = self.tr("This record is approved, so the text is locked. A Reviewer "
                                  "can reopen it to make changes."), "hint"
        elif record.status == RecordStatus.NEEDS_REVIEW and record.correcting:
            text, style = self.tr("Automatic correction will check this record soon. If you "
                                  "save changes first, it is left as you saved it."), "hint"
        elif record.status == RecordStatus.NEEDS_REVIEW and record.submitted_at \
                and record.submitted_by is None and record.ai_state == AiState.DONE:
            text = self.tr("Checked by automatic correction and sent for approval on {when}. "
                           "Look over the shaded changes and any words still marked, fix "
                           "what is wrong, then approve.").format(
                when=local_time(record.submitted_at))
            style = "hint"
        elif record.status == RecordStatus.NEEDS_REVIEW and record.submitted_at \
                and record.submitted_by is None and record.ai_state == AiState.FAILED:
            text = self.tr("Automatic correction could not finish, so this record was sent for "
                           "approval as it was read on {when}. Check the marked words, then "
                           "approve.").format(when=local_time(record.submitted_at))
            style = "hint"
        elif record.status == RecordStatus.NEEDS_REVIEW and record.submitted_at:
            text = self.tr("Submitted for review on {when}.").format(
                when=local_time(record.submitted_at))
            style = "hint"
        elif any(p.low_dpi for p in self.pages):
            text = self.tr("Some pages were scanned below 250 DPI, so more words may be wrong.")
        self.banner.setObjectName(style)
        # Re-apply the style for the new name. A fresh style sheet also redoes the padding,
        # which unpolish() + polish() alone leave at zero.
        self.banner.setStyleSheet(f"/* {style} */")
        self.banner.setText(text)
        self.banner.setVisible(bool(text))

    # ----------------------------------------------------------------- pages
    def edit_pages(self) -> None:
        """Turn, move, take out or split the record's pages."""
        if self.record is None or not self.maybe_save():
            return
        dialog = PagesDialog(self.ctx, self.record, self)
        try:
            dialog.load()
        except (ServiceError, OSError, imageio.UnsupportedFileError) as exc:
            show_error(self, exc)
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._apply_pages(dialog.edits)

    def _page_edits(self) -> list[PageEdit]:
        docs = self.ctx.services.documents
        return [PageEdit(p.uuid, p.user_rotation, p.part, p.removed_at is not None,
                         p.read_anyway) for p in docs.pages(self.record.id, include_removed=True)]

    def remove_blank_pages(self) -> None:
        """Take the pages found blank out of the record (they can be put back)."""
        if self.record is None or not self.maybe_save():
            return
        blank = {p.uuid for p in self.pages if p.blank}
        self._apply_pages([dataclasses.replace(e, removed=True) if e.uuid in blank else e
                           for e in self._page_edits()])

    def read_blank_pages(self) -> None:
        """Read the pages that were skipped as blank."""
        if self.record is None or not self.maybe_save():
            return
        blank = {p.uuid for p in self.pages if p.blank}
        self._apply_pages([dataclasses.replace(e, read_anyway=True) if e.uuid in blank else e
                           for e in self._page_edits()])

    def _apply_pages(self, edits: list[PageEdit]) -> None:
        record_id = self.record.id
        apply = self.ctx.services.pages.apply
        base = self.version_no or None
        try:
            try:
                with busy():
                    record = apply(self.ctx.user, record_id, edits, base_version_no=base)
            except ValidationError as exc:
                if exc.code != "pages_reread_edits" or not confirm(
                        self, self.tr("Read pages again"), message_for(exc.code)):
                    raise
                with busy():
                    record = apply(self.ctx.user, record_id, edits, base_version_no=base,
                                   reread_ok=True)
        except ValidationError as exc:
            if exc.code != "pages_reread_edits":
                show_error(self, exc)
            return
        except ServiceError as exc:
            show_error(self, exc)
            return
        if record.status == RecordStatus.IMPORTED:
            self.ctx.jobs.enqueue([record_id])
            self.status_message.emit(self.tr("Pages saved. The changed pages are being read."))
        else:
            self.status_message.emit(self.tr("Pages saved."))
        self.reload()
        self.record_changed.emit(record_id)

    # ----------------------------------------------------------------- word links
    def _on_scan_word(self, index: int) -> None:
        if not self.editor.select_ref(f"{self.current_page}:{index}"):
            self.status_message.emit(self.tr("That word is no longer in the text."))

    def _on_text_word(self, ref: str) -> None:
        parsed = parse_ref(ref)
        if parsed is None:
            return
        page, index = parsed
        if page != self.current_page and 0 <= page < self.page_box.count():
            self.page_box.setCurrentIndex(page)
        self.scan.highlight_word(index)

    def next_weak(self) -> None:
        """Jump to the next word that needs checking."""
        self.text_tabs.setCurrentWidget(self.editor)
        if self.record and not self.editor.next_weak():
            self.status_message.emit(self.tr("No words left to check."))

    def next_change(self) -> None:
        """Jump to the next word automatic correction changed."""
        self.text_tabs.setCurrentWidget(self.editor)
        if self.record and not self.editor.next_ai():
            self.status_message.emit(self.tr("No automatic changes in this text."))

    def previous_change(self) -> None:
        """Jump to the previous word automatic correction changed."""
        self.text_tabs.setCurrentWidget(self.editor)
        if self.record and not self.editor.next_ai(backward=True):
            self.status_message.emit(self.tr("No automatic changes in this text."))

    def mark_checked(self) -> None:
        """Accept the selected weak word(s) as correct."""
        self.text_tabs.setCurrentWidget(self.editor)
        if self.record and not self.editor.isReadOnly() and self.editor.mark_checked():
            self._update_state()
            self._show_page(self.current_page)

    # ----------------------------------------------------------------- workflow
    def _editable(self) -> bool:
        return bool(self.record and self.record.status in EDITABLE_STATUSES
                    and self.ctx.can(Permission.EDIT))

    def save_draft(self, quiet: bool = False) -> bool:
        """Save the text as a new version. Returns False if saving failed."""
        if not self._editable() or not self.editor.is_dirty():
            return True
        assert self.record is not None
        try:
            version = self.ctx.services.documents.save_draft(
                self.ctx.user, self.record.id, self.editor.to_document(), self.version_no)
            self.record = self.ctx.services.documents.get_record(self.record.id)
        except ServiceError as exc:
            show_error(self, exc)
            return False
        self.version_no = version.version_no
        self.editor.set_clean()
        self._update_state()
        self._show_page(self.current_page)
        self.record_changed.emit(self.record.id)
        if not quiet:
            self.status_message.emit(self.tr("Saved."))
        return True

    def maybe_save(self) -> bool:
        """Ask about unsaved changes. Returns False if the user cancels."""
        if not self._editable() or not self.editor.is_dirty():
            return True
        answer = QMessageBox.question(
            self, self.tr("Unsaved changes"),
            self.tr("Save your changes to {ref} first?").format(ref=self.record.ref_no),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Save:
            return self.save_draft()
        if answer == QMessageBox.StandardButton.Discard:
            self.editor.set_clean()
            return True
        return False

    def autosave(self) -> None:
        """Save quietly (before the session locks)."""
        self.save_draft(quiet=True)

    # ----------------------------------------------------------------- checking time
    def note_activity(self, now: float | None = None) -> None:
        """The keyboard or mouse was used while this screen is shown. Counts as checking
        time when the open record can be changed or approved by this person."""
        if self.record is None or not self._editable():
            return
        if self._checking_record != self.record.id:
            self.finish_timing()
            self._checking_record = self.record.id
            self._checking_since = dt.datetime.now(dt.UTC)
        self._checking.touch(time.monotonic() if now is None else now)

    def pause_timing(self) -> None:
        """A break: time until the next use of keyboard or mouse is not counted."""
        self._checking.stop()

    def finish_timing(self) -> None:
        """Keep the checking time of the record worked on (for the checking report). Never
        interrupts the work: a failure is only logged."""
        record_id, since = self._checking_record, self._checking_since
        seconds = self._checking.take()
        self._checking_record = self._checking_since = None
        if record_id is None or since is None:
            return
        try:
            self.ctx.services.checking.record(self.ctx.user, record_id, seconds, since)
        except (ServiceError, sqlite3.Error) as exc:
            log.warning("Checking time not kept: %s", type(exc).__name__)

    def _apply(self, action, done_message: str) -> bool:
        assert self.record is not None
        try:
            self.record = action()
        except ServiceError as exc:
            show_error(self, exc)
            self.reload()
            return False
        self.finish_timing()  # submitted, approved or returned: this sitting is over
        self._update_state()
        self.record_changed.emit(self.record.id)
        self.status_message.emit(done_message)
        return True

    def submit(self) -> None:
        """Encoder hands the record to a reviewer."""
        if not self.record or not self.save_draft():
            return
        record_id = self.record.id
        self._apply(lambda: self.ctx.services.documents.submit_for_review(self.ctx.user,
                                                                          record_id),
                    self.tr("Sent to a reviewer."))

    def approve(self) -> None:
        """Reviewer accepts the text."""
        if not self.record or not self.save_draft():
            return
        weak = self.editor.weak_count()
        if weak and not confirm(self, self.tr("Approve"), self.tr(
                "{n} word(s) are still marked for checking. Approve anyway?").format(n=weak)):
            return
        record_id = self.record.id
        self._apply(lambda: self.ctx.services.documents.approve(self.ctx.user, record_id),
                    self.tr("Approved."))

    def return_record(self) -> None:
        """Reviewer sends the record back with a note."""
        if not self.record or not self.save_draft():
            return
        dialog = NoteDialog(self)
        if dialog.exec() != NoteDialog.DialogCode.Accepted:
            return
        record_id, note = self.record.id, dialog.text()
        self._apply(lambda: self.ctx.services.documents.return_with_note(self.ctx.user,
                                                                         record_id, note),
                    self.tr("Returned to the encoder."))

    def reopen(self) -> None:
        """Put an approved record back into review."""
        if not self.record or not confirm(self, self.tr("Reopen"), self.tr(
                "Reopen this record so its text can be changed? It will need to be approved "
                "again.")):
            return
        record_id = self.record.id
        self._apply(lambda: self.ctx.services.documents.reopen(self.ctx.user, record_id),
                    self.tr("Reopened for review."))

    def save_details(self) -> None:
        """Save the record details form."""
        if not self.record:
            return
        record_id, meta = self.record.id, self.details.metadata()
        self._apply(lambda: self.ctx.services.documents.update_metadata(self.ctx.user,
                                                                        record_id, meta),
                    self.tr("Details saved."))
        if self.record:
            self.details.set_record(self.record)

    def export(self) -> None:
        """Write the .docx (and optional .doc/.txt) to the record's output folder."""
        if not self.record or not self.save_draft():
            return
        exports = self.ctx.services.exports
        dialog = ExportDialog(exports.available_formats(),
                              final=self.record.status in FINAL_STATUSES, parent=self,
                              can_mirror=exports.can_mirror(self.record.id))
        if dialog.exec() != ExportDialog.DialogCode.Accepted:
            return
        user, record_id, formats = self.ctx.user, self.record.id, dialog.formats()
        layout = dialog.layout()

        def work() -> ExportResult:
            return exports.export(user, record_id, formats, layout)

        try:
            if "doc" in formats:  # Word or LibreOffice takes a while to start
                result = run_with_wait(self, self.tr("Export"), self.tr(
                    "Making the old Word (.doc) file. This can take a minute."), work)
            elif layout == "mirror":  # a few seconds a page
                result = run_with_wait(self, self.tr("Export"), self.tr(
                    "Making the mirror copy, page by page."), work)
            elif "pdfa" in formats:  # pictures and original scans packed into the file
                result = run_with_wait(self, self.tr("Export"), self.tr(
                    "Making the archive PDF."), work)
            else:
                with busy():
                    result = work()
        except (ServiceError, OSError) as exc:
            show_error(self, exc)
            return
        except DocConversionError:
            QMessageBox.warning(self, self.tr("Export"), self.tr(
                "The .docx file was saved, but it could not be converted to .doc. "
                "Try again, or use the .docx file."))
            return
        self._export_finished(result)

    def _export_finished(self, result: ExportResult) -> None:
        exports = self.ctx.services.exports
        self.record = result.record
        self._update_state()
        self.record_changed.emit(self.record.id)
        names = "\n".join(path.name for path in result.files.values())
        box = QMessageBox(QMessageBox.Icon.Information, self.tr("Export finished"),
                          self.tr("Saved in the record's output folder:\n\n{files}")
                          .format(files=names), parent=self)
        open_button = box.addButton(self.tr("Open folder"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is open_button:
            open_folder(exports.output_dir(self.record))

    def redacted_copy(self) -> None:
        """Mark what to black out and export a copy to release."""
        if not self.record or not self.maybe_save():
            return
        dialog = RedactDialog(self.ctx, self.record, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result is not None:
            self._export_finished(dialog.result)

    def open_record_folder(self) -> None:
        """Show the record's folder in Explorer."""
        if self.record:
            open_folder(self.ctx.services.documents.record_path(self.record))
