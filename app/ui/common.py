"""Shared UI helpers: the session context, status badges, confirmations, busy cursor."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QLabel, QMessageBox, QWidget

from app.config import BootstrapConfig
from app.data.models import RecordStatus, User
from app.services.auth_service import Permission, can
from app.services.container import Services
from app.services.job_manager import JobManager
from app.ui.messages import STATUS_COLORS, status_label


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


def tr(text: str, context: str = "Common") -> str:
    """Translate a shared string."""
    return QCoreApplication.translate(context, text)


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


def set_badge(label: QLabel, status: RecordStatus | str) -> None:
    """Show a coloured status pill."""
    status = RecordStatus(status)
    label.setObjectName("badge")
    label.setText(status_label(status))
    label.setStyleSheet(f"background: {STATUS_COLORS[status]};")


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


def open_folder(path: Path) -> None:
    """Open a folder in Windows Explorer (or the platform's file manager)."""
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
