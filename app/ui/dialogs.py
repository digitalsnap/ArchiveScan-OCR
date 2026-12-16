"""Dialogs: sign-in / lock screen, first-run setup, passwords, notes, users, export choices."""

from __future__ import annotations

import sqlite3

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from app import APP_NAME, __version__
from app.data.models import Role, User
from app.services.auth_service import AuthService
from app.services.errors import ServiceError
from app.ui.loupe import LightPanel, Loupe, paint_lit
from app.ui.messages import friendly_error, message_for, role_label
from app.ui.theme import (
    CONTROL_EDGE,
    DISABLED_EDGE,
    GLASS,
    INK,
    MUTED,
    PAPER,
    RULE,
    WEAK_BG,
    semibold,
)

EDGE = (18, 16, 18, 16)  # px around the contents of a window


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


class _SignInTable(LightPanel):
    """The light table behind the sign-in glass, with the program's name faint on it."""

    def paintEvent(self, event: QPaintEvent) -> None:
        """The lit surface, then the name, half of it behind the glass."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = semibold(self.font())
        font.setPixelSize(max(40, round(self.width() * 0.152)))
        painter.setFont(font)
        painter.setPen(QColor("#CFDFE7"))
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), "ArchiveScan")
        painter.end()


class LoginDialog(QDialog):
    """Sign in, under the glass. In lock mode the username is fixed and 'Sign out' is
    offered instead of 'Cancel'."""

    SWITCH_USER = 2

    def __init__(self, auth: AuthService, locked_user: User | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.auth = auth
        self.user: User | None = None
        self.locked_user = locked_user
        self.setWindowTitle(self.tr("Sign in - {app}").format(app=APP_NAME))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 10)
        layout.setSpacing(8)
        table = _SignInTable()
        on_table = QVBoxLayout(table)
        on_table.setContentsMargins(0, 12, 0, 12)
        # the glass grows with the text size set in Windows, so the form always fits in it
        self.glass = Loupe(round(self.fontMetrics().height() * 27), rim=14)
        on_table.addWidget(self.glass, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(table, 1)
        self._build_form(locked_user)
        self.error = _error_label()
        layout.addWidget(self.error)
        foot = QHBoxLayout()
        for text, side in ((f"{APP_NAME} {__version__}", Qt.AlignmentFlag.AlignLeft),
                           (self.tr("Works without the internet"),
                            Qt.AlignmentFlag.AlignRight)):
            label = QLabel(text)
            label.setObjectName("hint")
            foot.addWidget(label, 0, side)
        layout.addLayout(foot)
        self.setMinimumWidth(round(self.glass.width() * 1.75))
        (self.password if locked_user else self.username).setFocus()

    def _build_form(self, locked_user: User | None) -> None:
        """Heading, fields and buttons inside the glass."""
        form = QVBoxLayout(self.glass)
        side = round(self.glass.width() * 0.215)
        form.setContentsMargins(side, round(self.glass.width() * 0.14), side,
                                round(self.glass.width() * 0.13))
        form.setSpacing(5)
        form.addStretch(1)
        heading = QLabel(self.tr("Session locked after 15 minutes without activity.")
                         if locked_user else self.tr("Sign in to ArchiveScan OCR"))
        heading.setObjectName("sectionTitle" if locked_user else "glassTitle")
        heading.setWordWrap(True)
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        form.addWidget(heading)
        form.addSpacing(6)
        self.username = QLineEdit(locked_user.username if locked_user else "")
        self.username.setReadOnly(locked_user is not None)
        self.password = _password()
        for text, field in ((self.tr("Username"), self.username),
                            (self.tr("Password"), self.password)):
            label = QLabel(text)
            label.setObjectName("hint")
            label.setBuddy(field)
            form.addWidget(label)
            form.addWidget(field)
        form.addSpacing(8)
        self.sign_in = QPushButton(self.tr("Sign in"))
        self.sign_in.setObjectName("glass")
        self.sign_in.setDefault(True)
        self.sign_in.clicked.connect(self.try_sign_in)
        form.addWidget(self.sign_in)
        other = QPushButton(self.tr("Sign out") if locked_user else self.tr("Cancel"))
        other.setAutoDefault(False)
        other.clicked.connect((lambda: self.done(self.SWITCH_USER)) if locked_user
                              else self.reject)
        form.addWidget(other)
        form.addStretch(1)

    def try_sign_in(self) -> None:
        """Check the password; close with Accepted on success."""
        try:
            user = self.auth.authenticate(self.username.text(), self.password.text())
        except (ServiceError, sqlite3.Error) as exc:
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

    def __init__(self, auth: AuthService, archive_path: str, note: str = "",
                 warning: bool = False, parent: QWidget | None = None) -> None:
        """``note``: where this computer's trial or licence stands (``warning``: ended)."""
        super().__init__(parent)
        self.auth = auth
        self.user: User | None = None
        self.setWindowTitle(self.tr("Welcome to {app}").format(app=APP_NAME))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*EDGE)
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
        self.trial = QLabel(note)
        self.trial.setWordWrap(True)
        self.trial.setObjectName("warning" if warning else "good")
        self.trial.setVisible(bool(note))
        layout.addWidget(self.trial)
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
        layout.setContentsMargins(*EDGE)
        self.setMinimumWidth(400)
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
        layout.setContentsMargins(*EDGE)
        self.setMinimumWidth(400)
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
        layout.setContentsMargins(*EDGE)
        self.setMinimumWidth(400)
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
        layout.setContentsMargins(*EDGE)
        self.setMinimumWidth(400)
        layout.addWidget(QLabel(self.tr("Temporary password for {user}:").format(user=username)))
        self.password = _password()
        layout.addWidget(self.password)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        make_primary(buttons.button(QDialogButtonBox.StandardButton.Ok))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class LayoutCard(QFrame):
    """One page layout to choose: a small page as it will look, and its button under it.
    A click anywhere on the card chooses it."""

    def __init__(self, button: QRadioButton, page: QPixmap | None, flowing: bool) -> None:
        super().__init__()
        self.button = button
        self.page = page
        self.flowing = flowing
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 168, 12, 10)
        # the words wrap in a label of their own: a button cannot wrap its text
        row = QHBoxLayout()
        row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        self.words = QLabel(button.text())
        self.words.setWordWrap(True)
        button.setAccessibleName(button.text())
        button.setText("")
        row.addWidget(self.words, 1)
        layout.addLayout(row)
        button.toggled.connect(lambda _on: self.update())

    def sizeHint(self) -> QSize:
        """Room for the page and two lines of words."""
        return QSize(290, 226)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Choose this layout."""
        if self.button.isEnabled():
            self.button.setChecked(True)
            self.button.setFocus()
        super().mousePressEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        """Card, light table, page."""
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform)
        chosen = self.button.isChecked()
        edge = GLASS if chosen else CONTROL_EDGE if self.button.isEnabled() else DISABLED_EDGE
        card = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setPen(QPen(QColor(edge), 2 if chosen else 1))
        painter.setBrush(QColor(PAPER))
        painter.drawRoundedRect(card, 12, 12)
        table = QRectF(8, 8, self.width() - 16, 150)
        paint_lit(painter, table, 8)
        sheet = QRectF(table.center().x() - 88, table.top() + 14, 176, table.height() - 14)
        painter.setPen(QPen(QColor("#9AAAB3"), 1))
        painter.setBrush(QColor(PAPER))
        painter.drawRect(sheet)
        inside = sheet.adjusted(1, 1, -1, 0)
        if not self.flowing and self.page is not None and not self.page.isNull():
            height = min(inside.height(), self.page.height() * inside.width()
                         / self.page.width())
            painter.drawPixmap(
                QRectF(inside.left(), inside.top(), inside.width(), height), self.page,
                QRectF(0, 0, self.page.width(), height * self.page.width() / inside.width()))
        else:
            self._paint_lines(painter, inside)
        painter.end()

    def _paint_lines(self, painter: QPainter, inside: QRectF) -> None:
        """A page of plain paragraphs, or of framed parts for a mirror copy."""
        painter.setPen(Qt.PenStyle.NoPen)
        y = inside.top() + 14
        for n, (start, share) in enumerate(((0.3, 0.4), (0.36, 0.28), (0.22, 0.56), (0.1, 0.8),
                                            (0.1, 0.8), (0.1, 0.34), (0.1, 0.8), (0.1, 0.62),
                                            (0.1, 0.8))):
            colour = INK if n == 2 else WEAK_BG if n == 5 else RULE if n > 2 else MUTED
            painter.setBrush(QColor(colour if n in (2, 5) else "#A99FB8"))
            painter.drawRect(QRectF(inside.left() + start * inside.width(), y,
                                    share * inside.width(), 5 if n == 2 else 3.4))
            y += 13


class ExportDialog(QDialog):
    """Choose output formats and the Word file's page layout. .docx is always written;
    .doc needs Word or LibreOffice; a mirror copy needs the record's page pictures, and only
    a mirror copy is also written as a PDF (ticked when the mirror copy is chosen). The
    mirror copy is chosen unless the record has no page pictures. The archive PDF (PDF/A)
    is for approved records only."""

    def __init__(self, available: dict[str, bool], final: bool,
                 parent: QWidget | None = None, can_mirror: bool = True,
                 page: QPixmap | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Export"))
        self.setMinimumWidth(640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*EDGE)
        layout.setSpacing(10)
        self.flowing = QRadioButton(self.tr("Flowing text (paragraphs you can edit freely)"))
        self.mirror = QRadioButton(self.tr("Mirror copy (looks like the original page)"))
        (self.mirror if can_mirror else self.flowing).setChecked(True)
        self.mirror.setEnabled(can_mirror)
        self._layouts = QButtonGroup(self)  # they stand on two cards: one choice all the same
        cards = QHBoxLayout()
        for button, picture in ((self.flowing, None), (self.mirror, page)):
            self._layouts.addButton(button)
            cards.addWidget(LayoutCard(button, picture, flowing=button is self.flowing))
        layout.addLayout(cards)
        hint = QLabel(self.tr("A mirror copy keeps logos, photos, boxes and shading exactly as "
                              "scanned and lays the text over them, editable, where it was "
                              "printed, as a Word file and a PDF. It takes a few seconds a "
                              "page.") if can_mirror else
                      self.tr("A mirror copy needs the page pictures saved when the record "
                              "was read. Read the record again to make one."))
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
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
        grid = QGridLayout()
        for n, box in enumerate((self.docx, self.doc, self.pdf, self.txt)):
            grid.addWidget(box, n // 2, n % 2)
        grid.addWidget(self.pdfa, 2, 0, 1, 2)
        layout.addLayout(grid)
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
        (self.mirror if can_mirror else self.flowing).setFocus()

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
