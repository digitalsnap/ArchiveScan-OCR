"""Main window: left navigation, the screens, status bar, idle lock and sign-out."""

from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QWidget,
)

from app import APP_NAME, __version__, config
from app.data.models import RecordStatus
from app.services.auth_service import IdleTimer, Permission
from app.ui.admin_view import AdminView
from app.ui.common import UiContext, confirm, open_folder
from app.ui.dialogs import ChangePasswordDialog, LoginDialog
from app.ui.import_view import ImportView
from app.ui.messages import role_label
from app.ui.queue_view import QueueView
from app.ui.review_editor import ReviewEditor
from app.ui.search_view import SearchView
from app.ui.settings_view import SettingsView

IDLE_CHECK_MS = 20_000
ACTIVITY_EVENTS = {QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel,
                   QEvent.Type.MouseMove}


class MainWindow(QMainWindow):
    """The signed-in session."""

    signed_out = Signal()
    closed = Signal()

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"{APP_NAME} — {ctx.user.display_name}")
        self.resize(1360, 860)
        self._signing_out = False
        self._locked = False
        self._lock_dialog: LoginDialog | None = None

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(210)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.screens: dict[str, QWidget] = {}
        self.import_view = ImportView(ctx) if ctx.can(Permission.IMPORT) else None
        self.queue = QueueView(ctx)
        self.search = SearchView(ctx)
        self.review = ReviewEditor(ctx)
        self.admin = AdminView(ctx) if ctx.can(Permission.MANAGE_USERS) else None
        self.settings = SettingsView(ctx) if ctx.can(Permission.MANAGE_SETTINGS) else None
        for key, label, widget in (
                ("import", self.tr("Import scans"), self.import_view),
                ("queue", self.tr("Work queue"), self.queue),
                ("search", self.tr("Search"), self.search),
                ("review", self.tr("Review"), self.review),
                ("admin", self.tr("Users and audit log"), self.admin),
                ("settings", self.tr("Settings"), self.settings)):
            if widget is None:
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.nav.addItem(item)
            self.stack.addWidget(widget)
            self.screens[key] = widget
        self.nav.currentRowChanged.connect(self._on_nav)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.nav)
        layout.addWidget(self.stack, 1)
        self.stack.setContentsMargins(12, 8, 12, 8)
        self.setCentralWidget(central)

        self._build_menu()
        self._build_status_bar()
        self._connect()
        self.go("queue")

        self.idle = IdleTimer()
        self.idle.touch()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(IDLE_CHECK_MS)
        self._idle_timer.timeout.connect(self.check_idle)
        self._idle_timer.start()

    # ----------------------------------------------------------------- building
    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu(self.tr("&File"))
        change = QAction(self.tr("Change my password…"), self)
        change.triggered.connect(self.change_password)
        sign_out = QAction(self.tr("Sign out"), self)
        sign_out.triggered.connect(self.sign_out)
        exit_action = QAction(self.tr("Exit"), self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(change)
        file_menu.addAction(sign_out)
        file_menu.addSeparator()
        file_menu.addAction(exit_action)
        help_menu = self.menuBar().addMenu(self.tr("&Help"))
        logs = QAction(self.tr("Open log folder"), self)
        logs.triggered.connect(lambda: open_folder(config.log_dir()))
        about = QAction(self.tr("About ArchiveScan OCR"), self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(logs)
        help_menu.addAction(about)

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        user = self.ctx.user
        self.user_label = QLabel(self.tr("Signed in: {name} ({role})").format(
            name=user.display_name, role=role_label(user.role)))
        ready, description = self.ctx.services.engine_status()
        self.engine_label = QLabel(self.tr("Text reading ready") if ready
                                   else self.tr("Text reading not available"))
        self.engine_label.setToolTip(description)
        if not ready:
            self.engine_label.setObjectName("warning")
        self.queue_label = QLabel()
        for widget in (self.queue_label, self.engine_label, self.user_label):
            bar.addPermanentWidget(widget)
        self._update_queue_label()

    def _connect(self) -> None:
        for screen in (self.import_view, self.queue, self.review, self.settings):
            if screen is not None and hasattr(screen, "status_message"):
                screen.status_message.connect(self.show_message)
        if self.import_view is not None:
            self.import_view.imported.connect(self._on_imported)
        self.queue.open_requested.connect(self.open_record)
        self.search.open_requested.connect(self.open_record)
        self.review.record_changed.connect(self._on_record_changed)
        jobs = self.ctx.jobs
        jobs.job_finished.connect(self._on_job_finished)
        jobs.queue_changed.connect(self._update_queue_label)

    # ----------------------------------------------------------------- navigation
    def go(self, key: str) -> None:
        """Show a screen by key."""
        for row in range(self.nav.count()):
            if self.nav.item(row).data(Qt.ItemDataRole.UserRole) == key:
                self.nav.setCurrentRow(row)
                return

    def current_key(self) -> str | None:
        """Key of the visible screen."""
        item = self.nav.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_nav(self, row: int) -> None:
        item = self.nav.item(row)
        if item is None:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        widget = self.screens[key]
        self.stack.setCurrentWidget(widget)
        if key == "queue":
            self.queue.refresh()
        elif key == "search":
            self.search.focus_query()
        elif key == "admin" and self.admin is not None:
            self.admin.refresh()

    def open_record(self, record_id: int) -> None:
        """Open a record in the review screen."""
        if self.review.open_record(record_id):
            self.go("review")

    def show_message(self, text: str) -> None:
        """Short message in the status bar."""
        self.statusBar().showMessage(text, 8000)

    def _on_imported(self, _ids: list) -> None:
        self.queue.schedule_refresh()

    def _on_record_changed(self, _record_id: int) -> None:
        self.queue.schedule_refresh()

    def _on_job_finished(self, record_id: int, status: str) -> None:
        review = self.review
        if review.record and review.record.id == record_id and not review.editor.is_dirty():
            review.reload()
        if status == RecordStatus.FAILED:
            self.show_message(self.tr("A record could not be read. See the Work queue."))
        self._update_queue_label()

    def _update_queue_label(self) -> None:
        busy = len(self.ctx.jobs.active_ids())
        if busy:
            self.queue_label.setText(self.tr("Reading {n} record(s)…").format(n=busy))
        else:
            waiting = self.ctx.services.documents.status_counts()[RecordStatus.NEEDS_REVIEW]
            self.queue_label.setText(self.tr("{n} record(s) need review").format(n=waiting))

    # ----------------------------------------------------------------- session
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Any keyboard or mouse use counts as activity."""
        if event.type() in ACTIVITY_EVENTS and not self._locked:
            self.idle.touch()
        return False

    def check_idle(self, now: dt.datetime | None = None) -> bool:
        """Lock the session after 15 minutes without activity. Returns True if it locked."""
        if self._locked or not self.idle.expired(now):
            return False
        self.lock_session()
        return True

    def lock_session(self) -> None:
        """Save, hide the record and ask for the password again."""
        if self._locked:
            return
        self._locked = True
        self.review.autosave()
        self.ctx.services.auth.record_logout(self.ctx.user, idle=True)
        self.centralWidget().hide()
        dialog = LoginDialog(self.ctx.services.auth, locked_user=self.ctx.user, parent=self)
        dialog.finished.connect(self._on_unlock)
        self._lock_dialog = dialog
        dialog.open()

    def _on_unlock(self, result: int) -> None:
        dialog, self._lock_dialog = self._lock_dialog, None
        self._locked = False
        self.centralWidget().show()
        if result == QDialog.DialogCode.Accepted and dialog is not None and dialog.user:
            self.ctx.user = dialog.user
            self.idle.touch()
        else:
            self._signing_out = True
            self.close()

    def change_password(self) -> None:
        """Change the signed-in user's password."""
        dialog = ChangePasswordDialog(self.ctx.services.auth, self.ctx.user, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.ctx.user = dialog.user
            self.show_message(self.tr("Password changed."))

    def sign_out(self) -> None:
        """End the session and return to the sign-in window."""
        if not self.review.maybe_save():
            return
        self.ctx.services.auth.record_logout(self.ctx.user)
        self._signing_out = True
        self.close()

    def show_about(self) -> None:
        """Version and engine information."""
        _ready, engine = self.ctx.services.engine_status()
        QMessageBox.about(self, self.tr("About ArchiveScan OCR"), self.tr(
            "{app} {version}\n\nReads scanned records and turns them into editable Word "
            "documents. Works fully offline: nothing is sent over the internet.\n\n"
            "Text reading: {engine}\nArchive: {archive}").format(
            app=APP_NAME, version=__version__, engine=engine,
            archive=self.ctx.services.archive_root))

    def closeEvent(self, event: QCloseEvent) -> None:
        """Ask about unsaved text and running jobs before quitting."""
        if not self._signing_out:
            if not self.review.maybe_save():
                event.ignore()
                return
            if self.ctx.jobs.is_busy() and not confirm(self, self.tr("Records are being read"), (
                    self.tr("Some records are still being read. Quit anyway? They will continue "
                            "the next time ArchiveScan OCR starts."))):
                event.ignore()
                return
            self.ctx.services.auth.record_logout(self.ctx.user)
        self._idle_timer.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        event.accept()
        if self._signing_out:
            self.signed_out.emit()
        else:
            self.closed.emit()
