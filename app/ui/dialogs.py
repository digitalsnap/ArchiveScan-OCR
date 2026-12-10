"""Dialogs: sign-in / lock screen, first-run setup, passwords, notes, users, export choices."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME
from app.data.models import Role, User
from app.services.auth_service import AuthService
from app.services.errors import ServiceError
from app.ui.messages import friendly_error, message_for, role_label


def _error_label() -> QLabel:
    label = QLabel()
    label.setObjectName("note")
    label.setWordWrap(True)
    label.hide()
    return label


def _password() -> QLineEdit:
    field = QLineEdit()
    field.setEchoMode(QLineEdit.EchoMode.Password)
    return field


class LoginDialog(QDialog):
    """Sign in. In lock mode the username is fixed and 'Sign out' is offered instead."""

    SWITCH_USER = 2

    def __init__(self, auth: AuthService, locked_user: User | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.auth = auth
        self.user: User | None = None
        self.locked_user = locked_user
        self.setWindowTitle(self.tr("Sign in - {app}").format(app=APP_NAME))
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        heading = QLabel(self.tr("Session locked after 15 minutes without activity.")
                         if locked_user else self.tr("Sign in to ArchiveScan OCR"))
        heading.setObjectName("pageTitle" if not locked_user else "hint")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        form = QFormLayout()
        self.username = QLineEdit(locked_user.username if locked_user else "")
        self.username.setReadOnly(locked_user is not None)
        self.password = _password()
        form.addRow(self.tr("Username"), self.username)
        form.addRow(self.tr("Password"), self.password)
        layout.addLayout(form)
        self.error = _error_label()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        self.sign_in = buttons.addButton(self.tr("Sign in"),
                                         QDialogButtonBox.ButtonRole.AcceptRole)
        self.sign_in.setObjectName("primary")
        self.sign_in.setDefault(True)
        if locked_user:
            switch = buttons.addButton(self.tr("Sign out"), QDialogButtonBox.ButtonRole.ResetRole)
            switch.clicked.connect(lambda: self.done(self.SWITCH_USER))
        else:
            buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.try_sign_in)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        (self.password if locked_user else self.username).setFocus()

    def try_sign_in(self) -> None:
        """Check the password; close with Accepted on success."""
        try:
            user = self.auth.authenticate(self.username.text(), self.password.text())
        except ServiceError as exc:
            self.error.setText(friendly_error(exc))
            self.error.show()
            self.password.clear()
            self.password.setFocus()
            return
        if self.locked_user and user.id != self.locked_user.id:
            self.error.setText(message_for("auth_invalid"))
            self.error.show()
            return
        self.user = user
        self.accept()

    def reject(self) -> None:
        """A locked session cannot be dismissed with Escape; only Sign in or Sign out."""
        if self.locked_user is None:
            super().reject()


class FirstRunDialog(QDialog):
    """Creates the first Administrator account."""

    def __init__(self, auth: AuthService, archive_path: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.auth = auth
        self.user: User | None = None
        self.setWindowTitle(self.tr("Welcome to {app}").format(app=APP_NAME))
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        title = QLabel(self.tr("Create the Administrator account"))
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        intro = QLabel(self.tr(
            "This is the first time ArchiveScan OCR is used with this archive. The "
            "Administrator manages user accounts and settings.\n\nRecords will be stored in:\n"
            "{path}\n(You can change this later in Settings.)").format(path=archive_path))
        intro.setWordWrap(True)
        intro.setObjectName("hint")
        layout.addWidget(intro)
        form = QFormLayout()
        self.full_name = QLineEdit()
        self.username = QLineEdit("admin")
        self.password = _password()
        self.confirm = _password()
        form.addRow(self.tr("Full name"), self.full_name)
        form.addRow(self.tr("Username"), self.username)
        form.addRow(self.tr("Password"), self.password)
        form.addRow(self.tr("Repeat password"), self.confirm)
        layout.addLayout(form)
        self.error = _error_label()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        make_primary(buttons.button(QDialogButtonBox.StandardButton.Ok)).setText(
            self.tr("Create account"))
        buttons.accepted.connect(self.create)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def create(self) -> None:
        """Validate and create the account."""
        if self.password.text() != self.confirm.text():
            self.error.setText(message_for("password_mismatch"))
            self.error.show()
            return
        try:
            self.user = self.auth.create_first_admin(self.username.text(), self.full_name.text(),
                                                     self.password.text())
        except ServiceError as exc:
            self.error.setText(friendly_error(exc))
            self.error.show()
            return
        self.accept()


class ChangePasswordDialog(QDialog):
    """Change one's own password (forced after an administrator reset)."""

    def __init__(self, auth: AuthService, user: User, forced: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.auth = auth
        self.user = user
        self.setWindowTitle(self.tr("Change password"))
        layout = QVBoxLayout(self)
        if forced:
            info = QLabel(self.tr("Please choose your own password before continuing."))
            info.setWordWrap(True)
            layout.addWidget(info)
        form = QFormLayout()
        self.current = _password()
        self.new = _password()
        self.confirm = _password()
        form.addRow(self.tr("Current password"), self.current)
        form.addRow(self.tr("New password"), self.new)
        form.addRow(self.tr("Repeat new password"), self.confirm)
        layout.addLayout(form)
        self.error = _error_label()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        make_primary(buttons.button(QDialogButtonBox.StandardButton.Ok))
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save(self) -> None:
        """Change the password."""
        if self.new.text() != self.confirm.text():
            self.error.setText(message_for("password_mismatch"))
            self.error.show()
            return
        try:
            self.user = self.auth.change_password(self.user, self.current.text(), self.new.text())
        except ServiceError as exc:
            self.error.setText(friendly_error(exc))
            self.error.show()
            return
        self.accept()


class NoteDialog(QDialog):
    """Reviewer's note when returning a record."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Return to encoder"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("What should the encoder fix?")))
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText(self.tr("For example: the date in paragraph 2 is wrong."))
        layout.addWidget(self.note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        make_primary(buttons.button(QDialogButtonBox.StandardButton.Ok)).setText(
            self.tr("Return"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def text(self) -> str:
        """The note."""
        return self.note.toPlainText().strip()


class UserDialog(QDialog):
    """Add a user, or edit name/role of an existing one."""

    def __init__(self, user: User | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Edit user") if user else self.tr("Add user"))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.username = QLineEdit(user.username if user else "")
        self.username.setReadOnly(user is not None)
        self.full_name = QLineEdit(user.full_name if user else "")
        self.role = QComboBox()
        for role in Role:
            self.role.addItem(role_label(role), str(role))
        self.role.setCurrentIndex(self.role.findData(str(user.role if user else Role.ENCODER)))
        form.addRow(self.tr("Username"), self.username)
        form.addRow(self.tr("Full name"), self.full_name)
        form.addRow(self.tr("Role"), self.role)
        self.password = _password()
        if user is None:
            form.addRow(self.tr("Temporary password"), self.password)
        layout.addLayout(form)
        if user is None:
            tip = QLabel(self.tr("The user must choose a new password at first sign-in."))
            tip.setObjectName("hint")
            layout.addWidget(tip)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        make_primary(buttons.button(QDialogButtonBox.StandardButton.Ok))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_role(self) -> Role:
        """Role chosen in the combo box."""
        return Role(self.role.currentData())


class ResetPasswordDialog(QDialog):
    """Administrator sets a temporary password for a user."""

    def __init__(self, username: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Reset password"))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr("Temporary password for {user}:").format(user=username)))
        self.password = _password()
        layout.addWidget(self.password)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        make_primary(buttons.button(QDialogButtonBox.StandardButton.Ok))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ExportDialog(QDialog):
    """Choose output formats and the Word file's page layout. .docx is always written;
    .doc needs Word or LibreOffice; a mirror copy needs the record's page pictures, and only
    a mirror copy is also written as a PDF (ticked when the mirror copy is chosen). The
    mirror copy is chosen unless the record has no page pictures. The archive PDF (PDF/A)
    is for approved records only."""

    def __init__(self, available: dict[str, bool], final: bool,
                 parent: QWidget | None = None, can_mirror: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Export"))
        layout = QVBoxLayout(self)
        pages = QGroupBox(self.tr("Page layout"))
        pages_layout = QVBoxLayout(pages)
        self.flowing = QRadioButton(self.tr("Flowing text (paragraphs you can edit freely)"))
        self.mirror = QRadioButton(self.tr("Mirror copy (looks like the original page)"))
        (self.mirror if can_mirror else self.flowing).setChecked(True)
        self.mirror.setEnabled(can_mirror)
        pages_layout.addWidget(self.flowing)
        pages_layout.addWidget(self.mirror)
        hint = QLabel(self.tr("A mirror copy keeps logos, photos, boxes and shading exactly as "
                              "scanned and lays the text over them, editable, where it was "
                              "printed, as a Word file and a PDF. It takes a few seconds a "
                              "page.") if can_mirror else
                      self.tr("A mirror copy needs the page pictures saved when the record "
                              "was read. Read the record again to make one."))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        pages_layout.addWidget(hint)
        layout.addWidget(pages)
        self.docx = QCheckBox(self.tr("Word document (.docx)"))
        self.docx.setChecked(True)
        self.docx.setEnabled(False)
        self.txt = QCheckBox(self.tr("Plain text (.txt)"))
        self.doc = QCheckBox(self.tr("Old Word format (.doc)"))
        self.doc.setEnabled(available.get("doc", False))
        self.pdf = QCheckBox(self.tr("PDF of the mirror copy (.pdf)"))
        self.pdf.setEnabled(False)
        self.mirror.toggled.connect(self._mirror_chosen)
        self._mirror_chosen(self.mirror.isChecked())
        self.pdfa = QCheckBox(self.tr("Archive PDF (PDF/A: page pictures with searchable text, "
                                      "original scan inside)"))
        self.pdfa.setEnabled(final and can_mirror and available.get("pdfa", False))
        self.pdfa.setToolTip(self.tr("For keeping: the pages as checked in review, the "
                                     "approved text behind them, and the untouched scan "
                                     "file attached.") if final else
                             self.tr("Available once the record is approved."))
        for box in (self.docx, self.doc, self.pdf, self.pdfa, self.txt):
            layout.addWidget(box)
        if not available.get("doc", False):
            missing = QLabel(self.tr("The .doc option needs Microsoft Word or LibreOffice, "
                                     "and neither is installed on this computer."))
            missing.setObjectName("hint")
            missing.setWordWrap(True)
            layout.addWidget(missing)
        state = QLabel(self.tr("This record is approved: the file is final and has no "
                               "highlights.") if final else
                       self.tr("This record is not approved yet: words that still need "
                               "checking are highlighted in yellow."))
        state.setWordWrap(True)
        state.setObjectName("hint" if final else "warning")
        layout.addWidget(state)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        make_primary(buttons.button(QDialogButtonBox.StandardButton.Ok)).setText(
            self.tr("Export"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _mirror_chosen(self, chosen: bool) -> None:
        """A mirror copy comes as a PDF too unless unticked; flowing text never does."""
        self.pdf.setEnabled(chosen)
        self.pdf.setChecked(chosen)

    def layout(self) -> str:
        """The Word file's page layout: "flowing" or "mirror"."""
        return "mirror" if self.mirror.isChecked() else "flowing"

    def formats(self) -> tuple[str, ...]:
        """Selected formats."""
        chosen = ["docx"]
        if self.doc.isChecked():
            chosen.append("doc")
        if self.pdf.isChecked() and self.mirror.isChecked():
            chosen.append("pdf")
        if self.pdfa.isChecked() and self.pdfa.isEnabled():
            chosen.append("pdfa")
        if self.txt.isChecked():
            chosen.append("txt")
        return tuple(chosen)


def make_primary(button: QPushButton) -> QPushButton:
    """Style a button as the main action of a screen."""
    button.setObjectName("primary")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button
