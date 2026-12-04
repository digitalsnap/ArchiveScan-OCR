"""Shared UI helpers: the session context, status badges, confirmations, busy cursor,
and a wait window for slower work done in the background."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPaintEvent,
)
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QMessageBox,
    QProgressBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.config import BootstrapConfig
from app.data.models import RecordStatus, User
from app.services.auth_service import Permission, can
from app.services.container import Services
from app.services.job_manager import JobManager
from app.ui.messages import STATUS_COLORS, STATUS_TAB_COLORS, status_label
from app.ui.theme import tabular_figures

ROW_HEIGHT = 34


@dataclass
class UiContext:
    """What every screen needs: services, the signed-in user, the OCR queue, bootstrap config."""

    services: Services
    user: User
    jobs: JobManager
    config: BootstrapConfig

    def can(self, permission: Permission) -> bool:
        """Shortcut for permission checks."""
        return can(self.user, permission)


def page_title(text: str) -> QLabel:
    """Large heading at the top of a screen."""
    label = QLabel(text)
    label.setObjectName("pageTitle")
    return label


def hint(text: str) -> QLabel:
    """Muted helper text."""
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


def paint_status_tab(painter: QPainter, rect: QRectF, status: RecordStatus | str) -> None:
    """The coloured file tab that marks a record's status, rounded on its open (right) edge.
    Always shown next to the status in words, never instead of it."""
    path = QPainterPath()
    path.addRoundedRect(rect.adjusted(-3, 0, 0, 0), 3, 3)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setClipRect(rect)
    painter.fillPath(path, QColor(STATUS_TAB_COLORS[RecordStatus(status)]))
    painter.restore()


class StatusLabel(QLabel):
    """A record's status in words after its coloured file tab (see ``set_badge``)."""

    TAB_WIDTH = 8

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.status: RecordStatus | None = None

    def paintEvent(self, event: QPaintEvent) -> None:
        """The words as usual, then the tab in the left padding."""
        super().paintEvent(event)
        if self.status is None:
            return
        painter = QPainter(self)
        tab = QRectF(0, 3, self.TAB_WIDTH, max(0, self.height() - 6))
        paint_status_tab(painter, tab, self.status)
        painter.end()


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
    tabular_figures(table)
    return table


def set_badge(label: QLabel, status: RecordStatus | str) -> None:
    """Show a record's status in its colour (with its file tab on a ``StatusLabel``)."""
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


def run_with_wait[T](parent: QWidget | None, title: str, text: str,
                     work: Callable[[], T]) -> T:
    """Run ``work`` in a background thread behind a ``WaitDialog`` and return its result.

    The window keeps repainting (Windows does not mark it "Not Responding") and other
    windows take no clicks until the work is done. Errors from ``work`` are raised here.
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

    dialog = WaitDialog(title, text, parent)
    dialog.show()
    threading.Thread(target=target, name="ui-wait", daemon=True).start()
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
