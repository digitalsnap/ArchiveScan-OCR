"""Main window: left navigation, the screens, status bar, idle lock and sign-out."""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable

from PySide6.QtCore import (
    QEvent,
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
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME, __version__, config
from app.data.models import RecordStatus
from app.logsafe import describe
from app.services.auth_service import IdleTimer, Permission
from app.services.errors import ServiceError
from app.services.folder_watch import FolderWatcher, check_folder
from app.services.licence_service import LicenceStatus
from app.ui.admin_view import AdminView
from app.ui.common import UiContext, confirm, fit_to_screen, open_folder, show_dialog
from app.ui.controls import DaysTile
from app.ui.dialogs import ChangePasswordDialog, LoginDialog
from app.ui.icons import paint_icon
from app.ui.import_view import ImportView
from app.ui.licence_dialog import (
    LicenceDialog,
    days_tile,
    needs_attention,
    notice_after_sign_in,
    short_text,
)
from app.ui.messages import message_for, role_label
from app.ui.queue_view import QueueView
from app.ui.review_editor import ReviewEditor
from app.ui.search_view import SearchView
from app.ui.settings_view import SettingsView
from app.ui.slides import elided_lines
from app.ui.theme import (
    CONTROL_EDGE,
    GLASS,
    HOVER,
    INK,
    PAPER,
    RAIL,
    restyle,
    semibold,
)

Index = QModelIndex | QPersistentModelIndex
log = logging.getLogger(__name__)

IDLE_CHECK_MS = 20_000
LICENCE_CHECK_MS = 60_000  # a new day is noticed within a minute ...
LICENCE_TICKS = 10         # ... and the licence is looked at again every 10 minutes
ACTIVITY_EVENTS = {QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel,
                   QEvent.Type.MouseMove}
RAIL_WIDTH = 98
ICON = 23
COUNT_ROLE = Qt.ItemDataRole.UserRole + 1  # number shown on a screen's tile


class NavList(QListWidget):
    """The rail's screen list, one tile under the other, as tall as its tiles."""

    def sizeHint(self) -> QSize:
        """All tiles, so the days tile can sit right under them."""
        height = sum(self.sizeHintForRow(row) for row in range(self.count()))
        return QSize(RAIL_WIDTH, height + 2 * self.frameWidth() + 2)

    def minimumSizeHint(self) -> QSize:
        """On a low screen the list scrolls instead of pushing the window taller."""
        return QSize(RAIL_WIDTH, 90)


class NavDelegate(QStyledItemDelegate):
    """One screen on the rail: icon over name, a white tile when it is the open one, and how
    many records wait for a person."""

    def _font(self, option: QStyleOptionViewItem) -> QFont:
        font = QFont(option.font)
        font.setPointSizeF(max(9.0, font.pointSizeF() * 0.93))
        return font

    def _lines(self, option: QStyleOptionViewItem, index: Index) -> list[str]:
        font = semibold(self._font(option))
        return elided_lines(index.data(Qt.ItemDataRole.DisplayRole) or "", font,
                            RAIL_WIDTH - 22, 2)

    def sizeHint(self, option: QStyleOptionViewItem, index: Index) -> QSize:
        """Icon, then one or two lines."""
        line = QFontMetrics(semibold(self._font(option))).height()
        return QSize(RAIL_WIDTH, 22 + ICON + 4 + line * len(self._lines(option, index)))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        """Tile, icon, name, count."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tile = QRectF(option.rect).adjusted(7, 3, -7, -3)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        if chosen or option.state & QStyle.StateFlag.State_MouseOver:
            painter.setPen(QPen(QColor(CONTROL_EDGE if chosen else RAIL), 1))
            painter.setBrush(QColor(PAPER if chosen else HOVER))
            painter.drawRoundedRect(tile, 10, 10)
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(QPen(QColor(GLASS), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(tile, 10, 10)
        icon = QRectF(tile.center().x() - ICON / 2, tile.top() + 8, ICON, ICON)
        paint_icon(painter, index.data(Qt.ItemDataRole.UserRole), icon, QColor(INK))
        font = self._font(option)
        if chosen:
            font = semibold(font)
        painter.setFont(font)
        painter.setPen(QColor(INK))
        metrics = QFontMetrics(font)
        y = icon.bottom() + 4
        for text in self._lines(option, index):
            painter.drawText(QRectF(tile.left(), y, tile.width(), metrics.height()),
                             int(Qt.AlignmentFlag.AlignCenter), text)
            y += metrics.height()
        if index.data(COUNT_ROLE):
            self._paint_count(painter, icon, str(index.data(COUNT_ROLE)), font)
        painter.restore()

    @staticmethod
    def _paint_count(painter: QPainter, icon: QRectF, text: str, base: QFont) -> None:
        font = QFont(base)
        font.setWeight(QFont.Weight.Bold)
        font.setPointSizeF(max(8.0, base.pointSizeF() - 0.8))
        metrics = QFontMetrics(font)
        height = metrics.height() + 2
        width = max(height, metrics.horizontalAdvance(text) + 10)
        pill = QRectF(icon.right() - 5, icon.top() - 6, width, height)
        painter.setPen(QPen(QColor(PAPER), 1.5))
        painter.setBrush(QColor(GLASS))
        painter.drawRoundedRect(pill, height / 2, height / 2)
        painter.setPen(QColor(PAPER))
        painter.setFont(font)
        painter.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), text)


class Emblem(QWidget):
    """The program's mark at the top of the rail: a small loupe."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(RAIL_WIDTH, 66)
        self.setToolTip(APP_NAME)

    def paintEvent(self, _event: QPaintEvent) -> None:
        """Rim, ring, glass."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = QPointF(self.width() / 2, 35)
        painter.setPen(QPen(QColor(CONTROL_EDGE), 1))
        painter.setBrush(QColor(HOVER))
        painter.drawEllipse(middle, 23, 23)
        painter.setPen(QPen(QColor(GLASS), 2.4))
        painter.setBrush(QColor(PAPER))
        painter.drawEllipse(middle, 18, 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(INK))
        for n, width in enumerate((17, 22, 13)):  # three lines of a page under the glass
            painter.drawRoundedRect(QRectF(middle.x() - 11, middle.y() - 8 + n * 6.4, width, 2.6),
                                    1.3, 1.3)
        painter.end()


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
        fit_to_screen(self)
        self._signing_out = False
        self._locked = False
        self._saved_at_lock = True
        self._lock_dialog: LoginDialog | None = None

        self.nav = NavList()
        self.nav.setObjectName("nav")
        self.nav.setAccessibleName(self.tr("Screens"))
        self.nav.setItemDelegate(NavDelegate(self.nav))
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav.setMouseTracking(True)
        self.nav.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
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

        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(RAIL_WIDTH + 1)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(0, 0, 1, 6)
        rail_layout.setSpacing(0)
        rail_layout.addWidget(Emblem())
        rail_layout.addWidget(self.nav)
        rail_layout.addStretch(1)
        self.days_tile = DaysTile()
        self.days_tile.clicked.connect(self.show_licence)
        rail_layout.addWidget(self.days_tile)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(rail)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.licence_banner = self._build_licence_banner()
        banner_row = QHBoxLayout()
        banner_row.setContentsMargins(16, 0, 16, 0)
        banner_row.addWidget(self.licence_banner)
        column.addLayout(banner_row)
        column.addWidget(self.stack, 1)
        layout.addLayout(column, 1)
        self.stack.setContentsMargins(10, 4, 10, 0)
        self.setCentralWidget(central)

        self.scanner = FolderWatcher(ctx.services.documents, ctx.services.settings, self)
        self.scanner.imported.connect(self._on_scanner_imported,
                                      Qt.ConnectionType.QueuedConnection)
        self.scanner.problem.connect(self._on_scanner_problem,
                                     Qt.ConnectionType.QueuedConnection)

        self._build_menu()
        self._build_status_bar()
        self._connect()
        self.go("queue")
        self.queue.focus_records()
        self.apply_watch_folder()
        self._licence_day = dt.date.today()
        self._licence_ticks = 0
        self.refresh_licence(fresh=True)
        self._licence_timer = QTimer(self)
        self._licence_timer.setInterval(LICENCE_CHECK_MS)
        self._licence_timer.timeout.connect(self._licence_tick)
        self._licence_timer.start()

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
        licence = QAction(self.tr("Licence…"), self)
        licence.triggered.connect(self.show_licence)
        about = QAction(self.tr("About ArchiveScan OCR"), self)
        about.triggered.connect(self.show_about)
        help_menu.addAction(licence)
        help_menu.addAction(logs)
        help_menu.addAction(about)

    def _build_licence_banner(self) -> QFrame:
        """The reminder under the menu after sign-in (trial or licence ending, or ended)."""
        banner = QFrame()
        banner.setObjectName("licenceBanner")
        row = QHBoxLayout(banner)
        row.setContentsMargins(12, 6, 8, 6)
        self.licence_text = QLabel()
        self.licence_text.setWordWrap(True)
        row.addWidget(self.licence_text, 1)
        details = QPushButton(self.tr("Licence…"))
        details.clicked.connect(self.show_licence)
        hide = QPushButton(self.tr("Hide"))
        hide.clicked.connect(banner.hide)
        row.addWidget(details)
        row.addWidget(hide)
        banner.hide()
        return banner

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
        self.licence_button = QPushButton()
        self.licence_button.setObjectName("licenceStatus")
        self.licence_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.licence_button.clicked.connect(self.show_licence)
        for widget in (self.queue_label, self.engine_label, self.licence_button,
                       self.user_label):
            bar.addPermanentWidget(widget)
        self._update_queue_label()

    def _connect(self) -> None:
        for screen in (self.import_view, self.queue, self.review, self.settings):
            if screen is not None and hasattr(screen, "status_message"):
                screen.status_message.connect(self.show_message)
        if self.import_view is not None:
            self.import_view.imported.connect(self._on_imported)
            self.import_view.licence_refused.connect(lambda: self.refresh_licence(fresh=True))
        if self.settings is not None:
            self.settings.watch_folder_changed.connect(self.apply_watch_folder)
        self.queue.open_requested.connect(self.open_record)
        self.queue.licence_refused.connect(lambda: self.refresh_licence(fresh=True))
        self.queue.pages_requested.connect(self.open_pages)
        self.search.open_requested.connect(self.open_record)
        self.review.record_changed.connect(self._on_record_changed)
        jobs = self.ctx.jobs
        jobs.job_finished.connect(self._on_job_finished)
        jobs.correction_finished.connect(self._on_correction_finished)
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
            self.review.editor.setFocus()

    def open_pages(self, record_id: int) -> None:
        """Open a record in the review screen with its page tools."""
        if self.review.open_record(record_id):
            self.go("review")
            self.review.editor.setFocus()
            self.review.edit_pages()

    def show_message(self, text: str) -> None:
        """Short message in the status bar."""
        self.statusBar().showMessage(text, 8000)

    def _on_imported(self, _ids: list) -> None:
        self.queue.schedule_refresh()

    # ----------------------------------------------------------------- scanner folder
    def apply_watch_folder(self) -> None:
        """Watch this computer's scanner folder (Settings) while this user is signed in."""
        folder = None
        if self.ctx.can(Permission.IMPORT) and self.ctx.config.watch_folder:
            try:
                folder = check_folder(self.ctx.config.watch_folder,
                                      self.ctx.services.archive_root)
            except ServiceError as exc:
                self.show_message(message_for(exc.code, **exc.params))
        self.scanner.set_folder(folder)
        if folder is None:
            self.scanner.stop()
        else:
            self.scanner.start(self.ctx.user)
        if self.import_view is not None:
            self.import_view.show_watch(folder)

    def _on_scanner_imported(self, ids: list) -> None:
        if self._signing_out:
            return
        self.ctx.jobs.enqueue(ids)
        self.show_message(self.tr("{n} scan(s) imported from the scanner folder. Reading has "
                                  "started.").format(n=len(ids)))
        self.queue.schedule_refresh()

    def _on_scanner_problem(self, code: str, name: str) -> None:
        text = message_for(code, name=name)
        self.show_message(self.tr("Scanner folder: {problem}").format(problem=text))
        if code in ("trial_ended", "licence_ended"):
            self.refresh_licence(fresh=True)

    # ----------------------------------------------------------------- licence
    def _licence_tick(self) -> None:
        self._licence_ticks += 1
        today = dt.date.today()
        if today != self._licence_day or self._licence_ticks >= LICENCE_TICKS:
            self._licence_day, self._licence_ticks = today, 0
            self.refresh_licence(fresh=True)

    def refresh_licence(self, fresh: bool = False) -> LicenceStatus:
        """Show the licence on the rail, in the status bar, in the reminder and on the import
        screen; returns it. A reminder put away comes back when it says something new."""
        status = self.ctx.services.licence.status(fresh=fresh)
        button = self.licence_button
        button.setText(short_text(status))
        button.setToolTip(self.tr("Licence details and this computer's machine code"))
        restyle(button, "licenceWarning" if needs_attention(status) else "licenceStatus")
        days = days_tile(status)
        self.days_tile.setVisible(days is not None)
        if days is not None:
            self.days_tile.show_days(*days, warning=needs_attention(status))
            self.days_tile.setToolTip(short_text(status))
        if self.import_view is not None:
            self.import_view.show_licence("" if status.allows_new_work else self.tr(
                "New scans cannot be imported or read until a licence is installed "
                "(Help > Licence)."))
        notice = notice_after_sign_in(status)
        if notice != self.licence_text.text():
            self.licence_text.setText(notice)
            self.licence_banner.setVisible(bool(notice))
        return status

    def show_licence(self) -> None:
        """Help > Licence."""
        dialog = LicenceDialog(self.ctx, self)
        dialog.installed.connect(self._on_licence_installed)
        show_dialog(dialog)

    def _on_licence_installed(self) -> None:
        status = self.refresh_licence(fresh=True)
        if status.allows_new_work:
            started = self.ctx.jobs.enqueue_pending()
            if started:
                self.show_message(self.tr("Reading {n} waiting record(s).").format(n=started))
        self.queue.schedule_refresh()

    def _on_record_changed(self, _record_id: int) -> None:
        self.queue.schedule_refresh()
        if self.admin is not None:
            self.admin.checking.out_of_date()

    def _on_job_finished(self, record_id: int, status: str) -> None:
        review = self.review
        if review.record and review.record.id == record_id and not review.editor.is_dirty():
            review.reload()
        if status == RecordStatus.FAILED:
            self.show_message(self.tr("A record could not be read. See the Work queue."))
        self._update_queue_label()

    def _on_correction_finished(self, record_id: int, _state: str) -> None:
        review = self.review
        if review.record and review.record.id == record_id and not review.editor.is_dirty():
            review.reload()
        self.queue.schedule_refresh()

    def _update_queue_label(self) -> None:
        busy = len(self.ctx.jobs.active_ids())
        correcting = self.ctx.jobs.correction_count()
        waiting = self.ctx.services.documents.status_counts()[RecordStatus.NEEDS_REVIEW]
        need_review = self.tr("{n} record(s) need review").format(n=waiting)
        if busy:
            self.queue_label.setText(self.tr("Reading {n} record(s)…").format(n=busy))
        elif correcting:
            self.queue_label.setText(
                self.tr("Correcting {n} record(s) automatically…").format(n=correcting))
        else:
            self.queue_label.setText(need_review)
        for row in range(self.nav.count()):
            item = self.nav.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == "queue":
                item.setData(COUNT_ROLE, waiting or None)
                item.setToolTip(need_review if waiting else "")

    # ----------------------------------------------------------------- session
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Any keyboard or mouse use counts as activity (and as checking time while the
        Review screen is shown). Time in other programs is not checking time."""
        if event.type() == QEvent.Type.ApplicationDeactivate:
            self.review.pause_timing()
        elif event.type() in ACTIVITY_EVENTS and not self._locked:
            self.idle.touch()
            if self.stack.currentWidget() is self.review:
                self.review.note_activity()
        return False

    def changeEvent(self, event: QEvent) -> None:
        """Back from the taskbar: the list was not read again while nobody could see it."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and not self.isMinimized():
            QTimer.singleShot(0, self.queue.catch_up)

    def check_idle(self, now: dt.datetime | None = None) -> bool:
        """Lock the session after 15 minutes without activity. Returns True if it locked."""
        if self._locked or not self.idle.expired(now):
            return False
        self.lock_session()
        return True

    def lock_session(self) -> None:
        """Hide the record, ask for the password again, then save. Hiding comes first: a full
        disk or a lost network drive must not leave the record on the screen."""
        if self._locked:
            return
        self._locked = True
        self.centralWidget().hide()
        self._cover_windows(True)
        self._ask_password()
        self._saved_at_lock = self._quietly(self.review.autosave) is True
        self._quietly(self.review.finish_timing)
        self._quietly(lambda: self.ctx.services.auth.record_logout(self.ctx.user, idle=True))

    def _ask_password(self) -> None:
        dialog = LoginDialog(self.ctx.services.auth, locked_user=self.ctx.user, parent=self)
        dialog.finished.connect(self._on_unlock)
        self._lock_dialog = dialog
        dialog.open()

    @staticmethod
    def _quietly(action: Callable[[], object]) -> object:
        """Do something while the screen is being locked; a failure is only logged."""
        try:
            return action()
        except Exception as exc:
            log.error("Not done while locking the screen: %s", describe(exc))
            return None

    def _cover_windows(self, covered: bool) -> None:
        """Make the program's other open windows (a page being redacted, a question)
        invisible while it is locked. Hiding them would end them."""
        popup = QApplication.activePopupWidget()
        if covered and popup is not None:
            popup.close()
        for window in QApplication.topLevelWidgets():
            if window is not self and window.isVisible() and window.isWindow():
                window.setWindowOpacity(0.0 if covered else 1.0)

    def _on_unlock(self, result: int) -> None:
        dialog, self._lock_dialog = self._lock_dialog, None
        if dialog is not None:
            dialog.deleteLater()
        record = self.review.record
        unsaved = not self._saved_at_lock and self.review.has_unsaved() and record is not None
        back = result == QDialog.DialogCode.Accepted and dialog is not None and dialog.user
        if not back and unsaved and not confirm(self, self.tr("Unsaved changes"), self.tr(
                "Your changes to {ref} could not be saved when the screen was locked. Sign out "
                "and lose them?").format(ref=record.ref_no)):
            self._ask_password()
            return
        self._locked = False
        self._cover_windows(False)
        self.centralWidget().show()
        if back:
            self.ctx.user = dialog.user
            if unsaved:
                QMessageBox.warning(self, self.tr("Unsaved changes"), self.tr(
                    "Your changes to {ref} could not be saved when the screen was locked. They "
                    "are still here: save them now.").format(ref=record.ref_no))
            self.idle.touch()
            if self.scanner.folder is not None:
                self.scanner.start(self.ctx.user)
        else:
            self._signing_out = True
            self.close()

    def change_password(self) -> None:
        """Change the signed-in user's password."""
        dialog = ChangePasswordDialog(self.ctx.services.auth, self.ctx.user, parent=self)
        if show_dialog(dialog) == QDialog.DialogCode.Accepted:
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
        self.review.finish_timing()
        self._idle_timer.stop()
        self._licence_timer.stop()
        self.scanner.stop()
        self.ctx.close_previews()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        event.accept()
        if self._signing_out:
            self.signed_out.emit()
        else:
            self.closed.emit()
