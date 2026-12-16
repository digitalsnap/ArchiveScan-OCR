"""Help > Licence: this computer's trial or licence, its machine code, installing a licence.

Also the short licence text of the status bar and the notice shown after sign-in.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.services.auth_service import Permission
from app.services.errors import ServiceError
from app.services.licence_service import (
    GRACE_DAYS,
    RENEW_WARNING_DAYS,
    TRIAL_DAYS,
    LicenceState,
    LicenceStatus,
)
from app.ui.common import UiContext, hint, page_title, section_title
from app.ui.controls import DaysDial
from app.ui.dialogs import make_primary
from app.ui.loupe import LightPanel
from app.ui.messages import message_for, show_error
from app.ui.theme import restyle

NOTICE_DAYS = 7  # a reminder after sign-in in the last week of a trial or licence
translate = QCoreApplication.translate  # lupdate collects translate("Licence", "...")


def short_text(status: LicenceStatus) -> str:
    """One line for the status bar."""
    left = status.days_left
    if status.state == LicenceState.TRIAL:
        return translate("Licence", "Trial: {n} day(s) left").format(n=left)
    if status.state == LicenceState.TRIAL_ENDED:
        return translate("Licence", "Trial ended: no new scans")
    if status.state == LicenceState.ACTIVE and status.licence is not None:
        if status.renewal_due:
            return translate("Licence", "Licence ends in {n} day(s)").format(n=left)
        ends = status.licence.ends.isoformat()
        return translate("Licence", "Licensed until {date}").format(date=ends)
    if status.state == LicenceState.GRACE:
        return translate("Licence", "Licence ended: {n} day(s) to renew").format(n=left)
    return translate("Licence", "Licence ended: no new scans")


def needs_attention(status: LicenceStatus) -> bool:
    """True when the status bar shows the licence as a warning."""
    return (not status.allows_new_work or status.renewal_due or status.clock_behind
            or (status.state == LicenceState.TRIAL and status.days_left <= NOTICE_DAYS))


def days_tile(status: LicenceStatus) -> tuple[int, int, str] | None:
    """Days left, what they count down from, and the words for them; None while a licence
    has more than 30 days to go and there is nothing to count."""
    left = status.days_left
    if status.state == LicenceState.TRIAL:
        words = (translate("Licence", "trial day left") if left == 1
                 else translate("Licence", "trial days left"))
        return left, TRIAL_DAYS, words
    if status.state == LicenceState.TRIAL_ENDED:
        return 0, TRIAL_DAYS, translate("Licence", "trial ended")
    if status.state == LicenceState.GRACE or (status.state == LicenceState.ACTIVE
                                              and status.renewal_due):
        total = GRACE_DAYS if status.state == LicenceState.GRACE else RENEW_WARNING_DAYS
        return left, total, (translate("Licence", "day to renew") if left == 1
                             else translate("Licence", "days to renew"))
    if status.state == LicenceState.EXPIRED:
        return 0, GRACE_DAYS, translate("Licence", "licence ended")
    return None


def _state_text(status: LicenceStatus) -> str:
    licence, left = status.licence, status.days_left
    if status.state == LicenceState.TRIAL and status.trial_ends is not None:
        return translate(
            "Licence", "This computer is on the 30-day trial. Everything works until {date} "
            "({n} day(s) left). To keep importing and reading scans after that, install a "
            "licence.").format(date=status.trial_ends.isoformat(), n=left)
    if status.state == LicenceState.ACTIVE and licence is not None:
        text = translate(
            "Licence", "This computer is licensed until {date} ({n} day(s) left).").format(
            date=(status.covered_until or licence.ends).isoformat(), n=left)
        if status.renewal_due:
            text += " " + translate(
                "Licence", "Renew before then, so new scans can still be read.")
        return text
    if status.state == LicenceState.GRACE and licence is not None and status.grace_ends:
        return translate(
            "Licence", "The licence ended on {end}. Everything still works until {grace} "
            "while the renewal goes through ({n} day(s) left). Install the renewed licence "
            "before then.").format(end=licence.ends.isoformat(),
                                   grace=status.grace_ends.isoformat(), n=left)
    if status.state == LicenceState.TRIAL_ENDED:
        return message_for("trial_ended")
    return message_for("licence_ended")


def explanation(status: LicenceStatus) -> str:
    """A few plain sentences about where this computer stands."""
    text = _state_text(status)
    if status.other_pc:
        text += " " + translate(
            "Licence", "The licence installed in this archive is for other computers.")
    if status.starts_later is not None and not status.covered_until:
        text += " " + translate(
            "Licence", "A licence that starts on {date} is installed.").format(
            date=status.starts_later.isoformat())
    if status.clock_behind:
        text += " " + translate(
            "Licence", "This computer's date looks wrong: it is earlier than a date "
            "ArchiveScan OCR has already seen. Set the correct date and time in Windows.")
    return text


def first_run_note(status: LicenceStatus) -> str:
    """What to say about the trial when the first account of an archive is made. The trial
    belongs to the computer, so for a new archive it may have started long ago."""
    if status.state != LicenceState.TRIAL:
        return explanation(status)
    if status.days_left >= TRIAL_DAYS:
        return translate("Licence", "The {n}-day trial starts today. Everything works during "
                         "the trial and no licence is needed yet.").format(n=TRIAL_DAYS)
    return explanation(status)


def notice_after_sign_in(status: LicenceStatus) -> str:
    """Text to show once after sign-in ("": nothing to say)."""
    if not status.allows_new_work or status.state == LicenceState.GRACE:
        return explanation(status)
    if status.state in (LicenceState.TRIAL, LicenceState.ACTIVE) \
            and status.days_left <= NOTICE_DAYS:
        return explanation(status)
    return ""


class LicenceDialog(QDialog):
    """Shows the licence or trial and installs licence files (Administrators)."""

    installed = Signal()

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle(self.tr("Licence"))
        self.setMinimumWidth(720)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        panel = LightPanel()
        top = QHBoxLayout(panel)
        top.setContentsMargins(16, 14, 20, 14)
        top.setSpacing(18)
        self.dial = DaysDial()
        top.addWidget(self.dial, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        self.heading = page_title("")
        self.heading.setWordWrap(True)
        words.addWidget(self.heading)
        self.state_label = QLabel()
        self.state_label.setWordWrap(True)
        words.addWidget(self.state_label)
        words.addSpacing(6)
        words.addWidget(section_title(self.tr("Always works, with or without a licence")))
        words.addWidget(hint(self.tr(
            "Opening, checking, approving, searching and exporting the records already here.")))
        words.addWidget(section_title(self.tr("Needs the trial or a licence")))
        words.addWidget(hint(self.tr("Importing new scans and reading them.")))
        words.addStretch(1)
        top.addLayout(words, 1)
        layout.addWidget(panel)

        self.details = QFormLayout()
        self.customer = QLabel()
        self.plan = QLabel()
        self.pcs = QLabel()
        self.dates = QLabel()
        for label in (self.customer, self.plan, self.pcs, self.dates):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details.addRow(self.tr("Licensed to:"), self.customer)
        self.details.addRow(self.tr("Plan:"), self.plan)
        self.details.addRow(self.tr("Computers:"), self.pcs)
        self.details.addRow(self.tr("Covers:"), self.dates)
        layout.addLayout(self.details)

        code_row = QHBoxLayout()
        self.code = QLineEdit(ctx.services.licence.machine_code())
        self.code.setReadOnly(True)
        self.code.setAccessibleName(self.tr("This computer's machine code:"))
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(12)
        self.code.setFont(mono)
        self.copy_button = QPushButton(self.tr("Copy"))
        self.copy_button.clicked.connect(self.copy_code)
        self._copied = QTimer(self)
        self._copied.setSingleShot(True)
        self._copied.setInterval(2000)
        self._copied.timeout.connect(lambda: self.copy_button.setText(self.tr("Copy")))
        code_row.addWidget(QLabel(self.tr("This computer's machine code:")))
        code_row.addWidget(self.code, 1)
        code_row.addWidget(self.copy_button)
        layout.addLayout(code_row)
        layout.addWidget(hint(self.tr(
            "When you buy or renew, send this code to your supplier. The licence file you "
            "get back names the computers it covers. ArchiveScan OCR never connects to the "
            "internet to check it.")))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.install_button = make_primary(QPushButton(self.tr("Open licence file…")))
        self.install_button.clicked.connect(self.install_dialog)
        if ctx.can(Permission.MANAGE_SETTINGS):
            buttons.addButton(self.install_button, QDialogButtonBox.ButtonRole.ActionRole)
        else:
            self.install_button.hide()
            layout.addWidget(hint(self.tr("An Administrator installs licence files.")))
        layout.addWidget(buttons)
        self.refresh()

    def refresh(self) -> None:
        """Show the current status."""
        status = self.ctx.services.licence.status(fresh=True)
        self.heading.setText(short_text(status))
        self.state_label.setText(explanation(status))
        restyle(self.state_label, "warning" if needs_attention(status) else "plain")
        days = days_tile(status)
        self.dial.setVisible(days is not None)
        if days is not None:
            self.dial.show_days(*days, warning=needs_attention(status))
        licence = status.licence
        for row in range(self.details.rowCount()):
            self.details.setRowVisible(row, licence is not None)
        if licence is not None:
            self.customer.setText(licence.customer)
            self.plan.setText(licence.plan)
            self.pcs.setText(self.tr("{n} (this computer is one of them)").format(n=licence.pcs))
            self.dates.setText(self.tr("{start} to {end}").format(
                start=licence.starts.isoformat(), end=licence.ends.isoformat()))

    def copy_code(self) -> None:
        """Put the machine code on the clipboard."""
        QGuiApplication.clipboard().setText(self.code.text())
        self.copy_button.setText(self.tr("Copied"))
        self._copied.start()

    def install_dialog(self) -> None:
        """Pick a licence file and install it."""
        name, _ = QFileDialog.getOpenFileName(self, self.tr("Open licence file"), "",
                                              self.tr("Licence files (*.lic);;All files (*)"))
        if name:
            self.install(Path(name))

    def install(self, path: Path) -> bool:
        """Install the licence file at ``path``; True when it was installed."""
        try:
            licence = self.ctx.services.licence.install_file(self.ctx.user, path)
        except ServiceError as exc:
            show_error(self, exc, self.tr("Licence"))
            return False
        self.refresh()
        self.installed.emit()
        status = self.ctx.services.licence.status()
        if licence.starts > status.today:
            text = self.tr("The licence is installed. It covers this computer from {start} to "
                           "{end}.")
        else:
            text = self.tr("The licence is installed. This computer is licensed until {end}.")
        QMessageBox.information(self, self.tr("Licence"), text.format(
            start=licence.starts.isoformat(), end=licence.ends.isoformat()))
        return True
