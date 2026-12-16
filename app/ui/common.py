"""Shared UI helpers: the session context, status badges, confirmations, busy cursor,
and a wait window for slower work done in the background."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import shiboken6
from PySide6.QtCore import (
    QEventLoop,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QGuiApplication,
    QPainter,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.config import BootstrapConfig
from app.data.models import Record, RecordStatus, User
from app.services.auth_service import Permission, can
from app.services.container import Services
from app.services.job_manager import JobManager
from app.ui.controls import paint_status_mark
from app.ui.messages import STATUS_COLORS, message_for, status_label
from app.ui.previews import Previews
from app.ui.theme import GLASS, tabular_figures

ROW_HEIGHT = 34
FRAME = QSize(16, 40)  # what Windows puts around a window: edges and title bar


@dataclass
class UiContext:
    """What every screen needs: services, the signed-in user, the OCR queue, bootstrap config."""

    services: Services
    user: User
    jobs: JobManager
    config: BootstrapConfig
    _previews: Previews | None = field(default=None, repr=False)

    @property
    def previews(self) -> Previews:
        """Small pictures of records, shared by every screen of this session."""
        if self._previews is None:
            self._previews = Previews(self.services.documents, self.services.glances)
        return self._previews

    def close_previews(self) -> None:
        """Stop reading pictures and let them go (sign-out, or the window closes)."""
        previews, self._previews = self._previews, None
        if previews is not None:
            previews.close()

    def can(self, permission: Permission) -> bool:
        """Shortcut for permission checks."""
        return can(self.user, permission)


def page_title(text: str) -> QLabel:
    """Large heading at the top of a screen."""
    label = QLabel(text)
    label.setObjectName("pageTitle")
    return label


class CutTitle(QLabel):
    """A heading of one line that ends in "…" where it does not fit; the tooltip has it all."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pageTitle")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.whole = ""

    def show_text(self, text: str) -> None:
        """Show ``text``, cut to the width there is."""
        self.whole = text
        self._cut()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Cut it for the new width."""
        super().resizeEvent(event)
        self._cut()

    def _cut(self) -> None:
        shown = self.fontMetrics().elidedText(self.whole, Qt.TextElideMode.ElideRight,
                                              max(0, self.width() - 2))
        if shown != self.text():
            self.setText(shown)
        self.setToolTip(self.whole if shown != self.whole else "")


def section_title(text: str) -> QLabel:
    """Heading of a part of a screen."""
    label = QLabel(text)
    label.setObjectName("sectionTitle")
    return label


def scrolling(margins: tuple[int, int, int, int], spacing: int = -1
              ) -> tuple[QScrollArea, QVBoxLayout]:
    """A column that scrolls where a low screen cannot show it all."""
    body = QWidget()
    body.setObjectName("scrolled")
    column = QVBoxLayout(body)
    column.setContentsMargins(*margins)
    if spacing >= 0:
        column.setSpacing(spacing)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(body)
    return scroll, column


def glass_action(button: QPushButton) -> QPushButton:
    """Style a button as the action on what is under the loupe."""
    button.setObjectName("glass")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def fit_to_screen(window: QWidget) -> None:
    """Open a window no larger than the screen, and tall enough for all its words. Qt itself
    opens a window at most two thirds as tall as the screen and then cuts wrapped texts."""
    parent = window.parentWidget()
    screen = parent.window().screen() if parent is not None else window.screen()
    room = screen.availableGeometry().size() - FRAME
    if window.testAttribute(Qt.WidgetAttribute.WA_Resized):  # it asked for a size
        window.resize(window.size().boundedTo(room))
        return
    window.ensurePolished()
    layout = QWidget.layout(window)  # one of our windows has a method of that name
    if layout is None:
        return
    width = min(max(window.minimumWidth(), layout.sizeHint().width()), room.width())
    height = max(layout.sizeHint().height(), layout.totalHeightForWidth(width))
    window.setMinimumHeight(min(height, room.height()))
    window.resize(width, min(height, room.height()))


def show_dialog(dialog: QDialog) -> int:
    """Run a dialog and let it go afterwards. A dialog with a parent otherwise stays in
    memory, with its page pictures, until the main window closes. Read what it holds before
    returning to the event loop."""
    fit_to_screen(dialog)
    try:
        return dialog.exec()
    finally:
        if shiboken6.isValid(dialog):  # gone already when the session was closed meanwhile
            dialog.deleteLater()


def hint(text: str) -> QLabel:
    """Muted helper text."""
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


def record_note(record: Record) -> str:
    """Why a record could not be read, or what the reviewer asked for ("": nothing)."""
    if record.status == RecordStatus.FAILED:
        return message_for(record.error or "ocr_failed")
    if record.status == RecordStatus.RETURNED and record.status_note:
        return record.status_note
    return ""


class StatusLabel(QLabel):
    """A record's status in words after its small mark (see ``set_badge``)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.status: RecordStatus | None = None

    def paintEvent(self, event: QPaintEvent) -> None:
        """The words as usual, then the mark in the left padding."""
        super().paintEvent(event)
        if self.status is None:
            return
        painter = QPainter(self)
        paint_status_mark(painter, QPointF(7, self.height() / 2), self.status)
        painter.end()


def paint_row_focus(painter: QPainter, option: QStyleOptionViewItem,
                    index: QModelIndex | QPersistentModelIndex) -> None:
    """Lines over and under the row the keyboard is on, while its table has the focus."""
    view = option.widget
    if not isinstance(view, QTableView) or not view.hasFocus() \
            or view.currentIndex().row() != index.row():
        return
    rect = option.rect
    for y in (rect.top(), rect.bottom() - 1):
        painter.fillRect(rect.left(), y, rect.width(), 2, QColor(GLASS))


class RowDelegate(QStyledItemDelegate):
    """Cells as usual; the row the keyboard is on can be seen."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        """The cell, then its part of the row's lines."""
        super().paint(painter, option, index)
        paint_row_focus(painter, option, index)


def ruled_table(table: QTableView, framed: bool = True) -> QTableView:
    """One look for every table: ruled rows, no grid, left headings, even-width digits.
    ``framed=False`` drops the outer border (for tables that already sit in a frame)."""
    table.setProperty("frameless", not framed)
    table.setShowGrid(False)
    table.setAlternatingRowColors(False)
    table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
    table.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    table.horizontalHeader().setHighlightSections(False)
    table.setItemDelegate(RowDelegate(table))
    tabular_figures(table)
    return table


def set_badge(label: QLabel, status: RecordStatus | str) -> None:
    """Show a record's status in its colour (with its mark on a ``StatusLabel``)."""
    status = RecordStatus(status)
    label.setObjectName("badge")
    label.setText(status_label(status))
    label.setStyleSheet(f"color: {STATUS_COLORS[status]};")
    if isinstance(label, StatusLabel):
        label.status = status
        label.update()


def confirm(parent: QWidget | None, title: str, text: str) -> bool:
    """Yes/No question; returns True for Yes."""
    answer = QMessageBox.question(parent, title, text,
                                  QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                  QMessageBox.StandardButton.No)
    return answer == QMessageBox.StandardButton.Yes


@contextlib.contextmanager
def busy() -> Iterator[None]:
    """Hourglass cursor for short synchronous work (never for OCR)."""
    QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QGuiApplication.restoreOverrideCursor()


class WaitDialog(QDialog):
    """Small window with a moving bar; it cannot be closed while the work runs."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        layout = QVBoxLayout(self)
        label = QLabel(text)
        label.setWordWrap(True)
        layout.addWidget(label)
        bar = QProgressBar()
        bar.setRange(0, 0)  # no known length: the bar keeps moving
        bar.setTextVisible(False)
        layout.addWidget(bar)
        self.setMinimumWidth(380)

    def reject(self) -> None:  # Esc does not close it
        """Ignored: the window closes itself when the work is done."""


class _Finished(QObject):
    done = Signal()


QUICK_S = 0.3  # work done sooner than this needs no wait window


def run_with_wait[T](parent: QWidget | None, title: str, text: str,
                     work: Callable[[], T], quick_s: float = 0.0) -> T:
    """Run ``work`` in a background thread behind a ``WaitDialog`` and return its result.

    The window keeps repainting (Windows does not mark it "Not Responding") and other
    windows take no clicks until the work is done. Errors from ``work`` are raised here.
    ``quick_s``: the dialog comes only when the work takes longer than this (``QUICK_S``), so
    it does not flash by for small work.
    """
    outcome: dict[str, object] = {}
    finished = _Finished()
    loop = QEventLoop()
    finished.done.connect(loop.quit, Qt.ConnectionType.QueuedConnection)

    def target() -> None:
        try:
            outcome["result"] = work()
        except BaseException as exc:  # handed to the GUI thread below
            outcome["error"] = exc
        finally:
            finished.done.emit()

    worker = threading.Thread(target=target, name="ui-wait", daemon=True)
    worker.start()
    if quick_s:  # the window keeps painting; keys and clicks wait
        QTimer.singleShot(round(quick_s * 1000), loop, loop.quit)
        with busy():
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    if not outcome:
        dialog = WaitDialog(title, text, parent)
        dialog.show()
        loop.exec()
        dialog.accept()
        dialog.deleteLater()
    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]
    return outcome["result"]  # type: ignore[return-value]


def open_folder(path: Path) -> None:
    """Open a folder in Windows Explorer (or the platform's file manager)."""
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
