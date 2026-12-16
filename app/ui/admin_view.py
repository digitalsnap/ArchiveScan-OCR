"""Administrator screen: user accounts, the audit log, checking time and system information.

A tab loads what it shows when it is opened, so signing in does not wait for any of them.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME, __version__, config, sysinfo
from app.data.models import AuditEntry, User
from app.engine.correct.base import ChooserStopped
from app.engine.correct.model_helper import SLOW_AVERAGE_S
from app.engine.exporters import doc_converter
from app.services.audit import list_audit
from app.services.auth_service import ROLE_PERMISSIONS, Permission
from app.services.correction import SpeedResult, speed_test
from app.services.errors import ServiceError
from app.ui.audit_words import ACTION_LABELS, action_label, in_words, item_name, raw_details
from app.ui.checking_view import CheckingTab
from app.ui.common import (
    QUICK_S,
    UiContext,
    confirm,
    hint,
    open_folder,
    page_title,
    ruled_table,
    run_with_wait,
    scrolling,
    section_title,
    show_dialog,
)
from app.ui.dialogs import ResetPasswordDialog, UserDialog, make_primary
from app.ui.loupe import LightPanel
from app.ui.messages import local_time, message_for, role_label, show_error
from app.ui.theme import GLASS, INK, MUTED

TIMELINE_LIMIT = 60  # entries in "What happened to this record"
PERMISSION_LABELS = {
    Permission.IMPORT: QT_TRANSLATE_NOOP("Roles", "import scans"),
    Permission.EDIT: QT_TRANSLATE_NOOP("Roles", "check and correct the text"),
    Permission.SUBMIT: QT_TRANSLATE_NOOP("Roles", "submit records for approval"),
    Permission.APPROVE: QT_TRANSLATE_NOOP("Roles", "approve or return records"),
    Permission.REOPEN: QT_TRANSLATE_NOOP("Roles", "reopen approved records"),
    Permission.EXPORT: QT_TRANSLATE_NOOP("Roles", "export"),
    Permission.DELETE: QT_TRANSLATE_NOOP("Roles", "remove records"),
    Permission.MANAGE_USERS: QT_TRANSLATE_NOOP("Roles", "manage users"),
    Permission.MANAGE_SETTINGS: QT_TRANSLATE_NOOP("Roles", "change settings"),
    Permission.VIEW_AUDIT: QT_TRANSLATE_NOOP("Roles", "see the audit log"),
}


def _lit(table: QWidget) -> tuple[LightPanel, QVBoxLayout]:
    """A lit panel with a table on it."""
    panel = LightPanel()
    column = QVBoxLayout(panel)
    column.setContentsMargins(10, 8, 10, 10)
    column.addWidget(table, 1)
    return panel, column


def _side_card(title: str, width: int = 330) -> tuple[QFrame, QVBoxLayout]:
    """A white card at the right with a scrolling body."""
    card = QFrame()
    card.setObjectName("card")
    card.setFixedWidth(width)
    frame = QVBoxLayout(card)
    frame.setContentsMargins(4, 8, 4, 6)
    heading = section_title(title)
    heading.setContentsMargins(12, 0, 12, 0)
    frame.addWidget(heading)
    scroll, column = scrolling((12, 2, 12, 6))
    frame.addWidget(scroll, 1)
    return card, column


def _table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    ruled_table(table, framed=False)  # the tab page is the frame
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    return table


class UsersTab(QWidget):
    """Add, change, reset, switch off and unlock accounts."""

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.users: list[User] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        self.table = _table([self.tr("Username"), self.tr("Full name"), self.tr("Role"),
                             self.tr("Account"), self.tr("Last sign-in")])
        self.table.setAccessibleName(self.tr("Users"))
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.doubleClicked.connect(lambda _i: self.edit_user())
        middle = QHBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(_lit(self.table)[0], 1)
        middle.addWidget(self._build_roles())
        layout.addLayout(middle, 1)
        bar = QHBoxLayout()
        self.add_button = make_primary(QPushButton(self.tr("Add user…")))
        self.add_button.clicked.connect(self.add_user)
        self.edit_button = QPushButton(self.tr("Edit…"))
        self.edit_button.clicked.connect(self.edit_user)
        self.reset_button = QPushButton(self.tr("Reset password…"))
        self.reset_button.clicked.connect(self.reset_password)
        self.active_button = QPushButton(self.tr("Switch off"))
        self.active_button.clicked.connect(self.toggle_active)
        self.unlock_button = QPushButton(self.tr("Unlock"))
        self.unlock_button.clicked.connect(self.unlock)
        for button in (self.add_button, self.edit_button, self.reset_button,
                       self.active_button, self.unlock_button):
            bar.addWidget(button)
        bar.addStretch(1)
        layout.addLayout(bar)
        self.refresh()

    def _build_roles(self) -> QFrame:
        """What each role can do, from the same table the program checks."""
        card, column = _side_card(self.tr("What each role can do"))
        for role, allowed in ROLE_PERMISSIONS.items():
            name = QLabel(role_label(role))
            name.setObjectName("figure")
            column.addWidget(name)
            words = [QCoreApplication.translate("Roles", text)
                     for permission, text in PERMISSION_LABELS.items() if permission in allowed]
            column.addWidget(hint(", ".join(words)))
            column.addSpacing(8)
        column.addStretch(1)
        return card

    def refresh(self) -> None:
        """Reload accounts."""
        auth = self.ctx.services.auth
        self.users = auth.list_users()
        self.table.setRowCount(len(self.users))
        for row, user in enumerate(self.users):
            if not user.active:
                state = self.tr("Switched off")
            elif auth.is_locked(user):
                state = self.tr("Locked until {time}").format(
                    time=local_time(user.locked_until, with_date=False))
            elif user.must_change_password:
                state = self.tr("Must change password")
            else:
                state = self.tr("Active")
            values = (user.username, user.full_name, role_label(user.role), state,
                      local_time(user.last_login_at))
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(value))
        self._update_buttons()

    def selected(self) -> User | None:
        """Selected account."""
        rows = self.table.selectionModel().selectedRows()
        return self.users[rows[0].row()] if rows else None

    def _update_buttons(self) -> None:
        user = self.selected()
        for button in (self.edit_button, self.reset_button, self.active_button):
            button.setEnabled(user is not None)
        self.unlock_button.setEnabled(bool(user and self.ctx.services.auth.is_locked(user)))
        self.active_button.setText(self.tr("Switch on") if user and not user.active
                                   else self.tr("Switch off"))

    def _run(self, action) -> None:
        try:
            action()
        except ServiceError as exc:
            show_error(self, exc)
        self.refresh()

    def add_user(self) -> None:
        """Create an account with a temporary password."""
        dialog = UserDialog(parent=self)
        if show_dialog(dialog) == UserDialog.DialogCode.Accepted:
            self._run(lambda: self.ctx.services.auth.create_user(
                self.ctx.user, dialog.username.text(), dialog.full_name.text(),
                dialog.selected_role(), dialog.password.text()))

    def edit_user(self) -> None:
        """Change name or role."""
        user = self.selected()
        if user is None:
            return
        dialog = UserDialog(user, parent=self)
        if show_dialog(dialog) == UserDialog.DialogCode.Accepted:
            self._run(lambda: self.ctx.services.auth.update_user(
                self.ctx.user, user.id, full_name=dialog.full_name.text(),
                role=dialog.selected_role()))

    def reset_password(self) -> None:
        """Set a temporary password."""
        user = self.selected()
        if user is None:
            return
        dialog = ResetPasswordDialog(user.username, parent=self)
        if show_dialog(dialog) == ResetPasswordDialog.DialogCode.Accepted:
            self._run(lambda: self.ctx.services.auth.reset_password(
                self.ctx.user, user.id, dialog.password.text()))

    def toggle_active(self) -> None:
        """Switch an account off or back on."""
        user = self.selected()
        if user is None:
            return
        if user.active and not confirm(self, self.tr("Switch off"), self.tr(
                "Switch off the account {user}? They will not be able to sign in.")
                .format(user=user.username)):
            return
        self._run(lambda: self.ctx.services.auth.update_user(self.ctx.user, user.id,
                                                             active=not user.active))

    def unlock(self) -> None:
        """Clear a lockout."""
        user = self.selected()
        if user is not None:
            self._run(lambda: self.ctx.services.auth.update_user(self.ctx.user, user.id,
                                                                 unlock=True))


class AuditTab(QWidget):
    """Read-only view of the audit log."""

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.entries: list[AuditEntry] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        self.action = QComboBox()
        self.action.setAccessibleName(self.tr("Action:"))
        self.action.addItem(self.tr("All actions"), None)
        for action in ACTION_LABELS:
            self.action.addItem(action_label(action), action)
        self.action.currentIndexChanged.connect(self.refresh)
        self.username = QLineEdit()
        self.username.setPlaceholderText(self.tr("Username"))
        self.username.setAccessibleName(self.tr("Username"))
        self.username.setMaximumWidth(200)
        self.username.returnPressed.connect(self.refresh)
        refresh = QPushButton(self.tr("Refresh"))
        refresh.clicked.connect(self.refresh)
        bar.addWidget(QLabel(self.tr("Action:")))
        bar.addWidget(self.action)
        bar.addWidget(self.username)
        bar.addWidget(refresh)
        bar.addWidget(hint(self.tr("The audit log cannot be changed or deleted. It shows "
                                   "the latest 500 entries for the chosen filter.")), 1)
        layout.addLayout(bar)
        self.table = _table([self.tr("Time"), self.tr("User"), self.tr("Action"),
                             self.tr("Item"), self.tr("Details")])
        self.table.setAccessibleName(self.tr("Audit log"))
        self.table.itemSelectionChanged.connect(self._show_story)
        middle = QHBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(_lit(self.table)[0], 1)
        card, column = _side_card(self.tr("What happened to this record"), 310)
        self.story = QLabel()
        self.story.setWordWrap(True)
        self.story.setTextFormat(Qt.TextFormat.RichText)
        self.story.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.story.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.story)
        column.addStretch(1)
        middle.addWidget(card)
        layout.addLayout(middle, 1)

    def refresh(self) -> None:
        """Reload entries."""
        self.entries = list_audit(self.ctx.services.db, limit=500,
                                  action=self.action.currentData(),
                                  username=self.username.text().strip() or None)
        self.table.clearSelection()
        self.table.setRowCount(0)  # else Qt measures every column again at each cell put in
        self.table.setRowCount(len(self.entries))
        for row, entry in enumerate(self.entries):
            values = (local_time(entry.at), entry.username or self.tr("(system)"),
                      action_label(entry.action), item_name(entry), in_words(entry))
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(value))
            self.table.item(row, 4).setToolTip(raw_details(entry))
        self._show_story()

    def _show_story(self) -> None:
        """Everything in the log about the chosen entry's record, oldest first."""
        rows = self.table.selectionModel().selectedRows()
        entry = self.entries[rows[0].row()] if rows else None
        if entry is None or entry.entity_type != "record" or not entry.entity_uuid:
            self.story.setText(html.escape(self.tr(
                "Choose an entry about a record to see everything that was done with it.")))
            return
        about = list_audit(self.ctx.services.db, limit=TIMELINE_LIMIT,
                           entity_uuid=entry.entity_uuid)
        parts = [f"<p><b>{html.escape(item_name(entry))}</b></p>"]
        for one in reversed(about):
            colour = GLASS if one.id == entry.id else INK
            words = in_words(one)
            parts.append(
                f"<p style='margin:0 0 9px 0'><span style='color:{MUTED}'>"
                f"{html.escape(local_time(one.at))} · "
                f"{html.escape(one.username or self.tr('(system)'))}</span><br>"
                f"<b style='color:{colour}'>{html.escape(action_label(one.action))}</b>"
                + (f"<br>{html.escape(words)}" if words else "") + "</p>")
        self.story.setText("".join(parts))


class SystemTab(QWidget):
    """Where things are and whether the OCR parts are installed."""

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        panel = LightPanel()
        grid = QGridLayout(panel)
        grid.setContentsMargins(20, 14, 20, 14)
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(2, 1)
        self.labels: dict[str, QLabel] = {}
        self.marks: dict[str, QLabel] = {}
        for row, (key, title) in enumerate((
                ("app", self.tr("Program")), ("engine", self.tr("Text reading")),
                ("languages", self.tr("Languages")),
                ("correction", self.tr("Automatic correction")),
                ("libreoffice", self.tr(".doc export")),
                ("database", self.tr("Database")), ("memory", self.tr("Memory")),
                ("archive", self.tr("Archive folder")), ("logs", self.tr("Log folder")))):
            name = QLabel(title)
            name.setObjectName("figure")
            grid.addWidget(name, row, 0, Qt.AlignmentFlag.AlignTop)
            self.marks[key] = QLabel()
            grid.addWidget(self.marks[key], row, 1, Qt.AlignmentFlag.AlignTop)
            label = QLabel()
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.labels[key] = label
            grid.addWidget(label, row, 2)
        grid.setRowStretch(len(self.labels), 1)
        layout.addWidget(panel, 1)
        bar = QHBoxLayout()
        for text, slot in ((self.tr("Open archive folder"),
                            lambda: open_folder(ctx.services.archive_root)),
                           (self.tr("Open log folder"), lambda: open_folder(config.log_dir())),
                           (self.tr("Check database"), self.check_database),
                           (self.tr("Test language model speed"), self.test_model_speed),
                           (self.tr("Refresh"), self.refresh)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            bar.addWidget(button)
            if slot == self.test_model_speed:
                self.speed_button = button
        bar.addStretch(1)
        layout.addLayout(bar)

    def _mark(self, key: str, ready: bool) -> None:
        """Say in a word whether a part works."""
        label = self.marks[key]
        label.setText(self.tr("Ready") if ready else self.tr("Look here"))
        label.setObjectName("good" if ready else "toCheck")
        label.style().unpolish(label)
        label.style().polish(label)

    def refresh(self) -> None:
        """Re-check the components."""
        services = self.ctx.services
        db = services.db
        self.labels["app"].setText(f"{APP_NAME} {__version__}")
        self.labels["archive"].setText(str(services.archive_root))
        self.labels["database"].setText(self.tr("schema version {v}, journal {mode}").format(
            v=db.schema_version(), mode=db.journal_mode()))
        ready, description = services.engine_status()
        self.labels["engine"].setText(description if ready else self.tr(
            "Not working: {problem}").format(problem=description))
        self._mark("engine", ready)
        try:
            languages = ", ".join(services.processing.engine.available_languages())
        except Exception:  # engine missing: already reported above
            languages = "-"
        self.labels["languages"].setText(languages)
        self._mark("languages", languages != "-")
        self.labels["correction"].setText(self._correction_text())
        self._mark("correction", services.settings.load().auto_correct)
        gate = self.ctx.jobs.gate
        memory = gate.memory()
        self.labels["memory"].setText(self.tr("{total} GB in total, {free} GB free now").format(
            total=f"{memory.total / sysinfo.GIB:.1f}",
            free=f"{memory.available / sysinfo.GIB:.1f}"))
        self.speed_button.setEnabled(gate.pack_finder() is not None)
        self.labels["libreoffice"].setText(self._doc_export_text())
        self._mark("libreoffice", bool(doc_converter.find_libreoffice()
                                       or doc_converter.word_available()))
        self.labels["logs"].setText(str(config.log_dir()))

    def _correction_text(self) -> str:
        """Whether unsure words are corrected, and whether the language model helps."""
        if not self.ctx.services.settings.load().auto_correct:
            return self.tr("Switched off in Settings. Records are sent for review as they "
                           "were read.")
        status = self.ctx.jobs.gate.status()
        if not status.usable:
            return self.tr("On, using the word lists only. {reason}").format(
                reason=message_for(status.reason or "model_missing"))
        text = self.tr("On. Language model {name}, using {n} processor core(s).").format(
            name=status.name, n=status.threads)
        if status.average_seconds:
            text += " " + self.tr("About {seconds} seconds per word.").format(
                seconds=f"{status.average_seconds:.1f}")
        return text

    def test_model_speed(self) -> None:
        """Start the language model once and time a few synthetic questions."""
        title = self.tr("Test language model speed")
        gate = self.ctx.jobs.gate
        pack = gate.pack_finder()
        memory = gate.memory()
        problem = None
        if pack is None:
            problem = message_for("model_missing")
        elif self.ctx.jobs.correction_count():
            problem = self.tr("Records are being corrected right now. Try again when the "
                              "Work queue has finished.")
        elif memory.available and memory.available < sysinfo.MODEL_MIN_FREE_RAM:
            problem = message_for("low_memory")
        if problem or pack is None:
            QMessageBox.information(self, title, problem or "")
            return
        threads = sysinfo.model_threads(self.ctx.services.settings.load().ai_cores)
        try:
            result: SpeedResult = run_with_wait(
                self, title, self.tr("Starting the language model and asking it a few "
                                     "questions. On older computers this takes a minute…"),
                lambda: speed_test(pack, threads))
        except ChooserStopped as exc:
            QMessageBox.warning(self, title, self.tr(
                "The language model took longer than 30 seconds to answer, which is too slow "
                "for this computer.") if exc.code == "model_timeout"
                else message_for("model_missing" if exc.code == "model_missing"
                                 else "model_load_failed"))
            return
        text = self.tr("Started in {load} seconds, then about {seconds} seconds per word, "
                       "using {n} processor core(s).").format(
            load=f"{result.load_seconds:.0f}", seconds=f"{result.seconds_per_word:.1f}",
            n=threads)
        if result.seconds_per_word > SLOW_AVERAGE_S:
            text += " " + self.tr("That is too slow: on this computer the language model "
                                  "switches itself off and leaves those words for the "
                                  "approver.")
        QMessageBox.information(self, title, text)
        self.refresh()

    def _doc_export_text(self) -> str:
        """Which program makes .doc files on this PC."""
        word = doc_converter.find_word() if doc_converter.word_available() else None
        soffice = doc_converter.find_libreoffice()
        lines = []
        if word:
            lines.append(self.tr("Microsoft Word: {path}").format(path=word))
        if soffice:
            lines.append((self.tr("LibreOffice, if Word fails: {path}") if word else
                          self.tr("LibreOffice: {path}")).format(path=soffice))
        return "\n".join(lines) or self.tr(
            "Neither Microsoft Word nor LibreOffice is installed, so .doc export is "
            "switched off.")

    def check_database(self) -> None:
        """Run SQLite's integrity check."""
        ok = run_with_wait(self, self.tr("Check database"),
                           self.tr("Checking the database. Please wait."),
                           self.ctx.services.db.integrity_ok, quick_s=QUICK_S)
        self._mark("database", ok)
        if ok:
            self.labels["database"].setText(self.labels["database"].text() + " · "
                                            + self.tr("check passed"))
        else:
            QMessageBox.critical(self, self.tr("Check database"), self.tr(
                "The database check found a problem. Close ArchiveScan OCR, make a copy of the "
                "whole archive folder, and ask your IT support for help."))


class AdminView(QWidget):
    """Tabs for users, audit log and system information."""

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addWidget(page_title(self.tr("Users and audit log")))
        self.tabs = QTabWidget()
        self.users = UsersTab(ctx)
        self.audit = AuditTab(ctx)
        self.checking = CheckingTab(ctx)
        self.system = SystemTab(ctx)
        self.tabs.addTab(self.users, self.tr("Users"))
        self.tabs.addTab(self.audit, self.tr("Audit log"))
        self.tabs.addTab(self.checking, self.tr("Checking time"))
        self.tabs.addTab(self.system, self.tr("System"))
        self.tabs.currentChanged.connect(self._on_tab)
        layout.addWidget(self.tabs, 1)

    def _on_tab(self, index: int) -> None:
        widget = self.tabs.widget(index)
        if widget is self.checking:
            self.checking.open()  # slow to work out: kept for a while
        elif widget is not None:
            widget.refresh()

    def refresh(self) -> None:
        """Reload the visible tab."""
        self._on_tab(self.tabs.currentIndex())
