"""Plain-language, translatable text for errors, statuses and roles.

Messages are written for records-office staff: say what happened and what to do next,
without technical terms. Strings are marked with QT_TRANSLATE_NOOP so lupdate collects them
and translated at display time.
"""

from __future__ import annotations

import datetime as dt
import logging
import sqlite3

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication
from PySide6.QtWidgets import QMessageBox, QWidget

from app.data.models import RecordStatus, Role
from app.logsafe import describe
from app.services.errors import ServiceError

log = logging.getLogger(__name__)
CTX = "Messages"

# Qt writes the text of standard buttons itself and looks it up under this name. They are
# listed here only so that they are translated with everything else.
QT_BUTTONS = (
    QT_TRANSLATE_NOOP("QPlatformTheme", "OK"), QT_TRANSLATE_NOOP("QPlatformTheme", "Cancel"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "Close"), QT_TRANSLATE_NOOP("QPlatformTheme", "Save"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "Discard"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "&Yes"), QT_TRANSLATE_NOOP("QPlatformTheme", "&No"),
)

MESSAGES: dict[str, str] = {
    "not_found": QT_TRANSLATE_NOOP(
        "Messages", "This record could not be found. It may have been deleted. "
        "Refresh the list and try again."),
    "permission_denied": QT_TRANSLATE_NOOP(
        "Messages", "Your account is not allowed to do this. Ask a Reviewer or an "
        "Administrator."),
    "invalid_state": QT_TRANSLATE_NOOP(
        "Messages", "This record cannot be changed right now because of its status. "
        "Refresh and try again."),
    "conflict": QT_TRANSLATE_NOOP(
        "Messages", "Someone else saved a newer version of this record while you were "
        "working, so your changes were not saved. Copy any text you need, then open the "
        "record again."),
    "newer_text": QT_TRANSLATE_NOOP(
        "Messages", "Someone else saved a newer text of this record while it was open here. "
        "The newer text is shown now. Check it, then try again."),
    "auth_invalid": QT_TRANSLATE_NOOP("Messages", "Wrong username or password."),
    "auth_remaining": QT_TRANSLATE_NOOP(
        "Messages", "{remaining} more wrong attempt(s) will lock this account for 15 minutes."),
    "auth_locked": QT_TRANSLATE_NOOP(
        "Messages", "This account is locked after too many wrong passwords. Try again after "
        "{time}, or ask an Administrator to unlock it."),
    "auth_inactive": QT_TRANSLATE_NOOP(
        "Messages", "This account has been switched off. Ask an Administrator."),
    "password_too_short": QT_TRANSLATE_NOOP(
        "Messages", "Passwords must have at least {minimum} characters."),
    "password_only_digits": QT_TRANSLATE_NOOP(
        "Messages", "A password cannot be only numbers. Add some letters."),
    "password_unchanged": QT_TRANSLATE_NOOP(
        "Messages", "Choose a password that is different from the current one."),
    "password_mismatch": QT_TRANSLATE_NOOP(
        "Messages", "The two passwords do not match. Type them again."),
    "username_invalid": QT_TRANSLATE_NOOP(
        "Messages", "Usernames use 3 to 32 letters, numbers, dots, dashes or underscores, "
        "with no spaces."),
    "username_taken": QT_TRANSLATE_NOOP("Messages", "That username is already used."),
    "last_admin": QT_TRANSLATE_NOOP(
        "Messages", "There must always be at least one active Administrator."),
    "first_admin_exists": QT_TRANSLATE_NOOP(
        "Messages", "The Administrator account has already been created."),
    "ref_no_taken": QT_TRANSLATE_NOOP(
        "Messages", "Reference number {ref_no} is already used by another record."),
    "ref_no_required": QT_TRANSLATE_NOOP("Messages", "Enter a reference number."),
    "date_invalid": QT_TRANSLATE_NOOP("Messages", "The document date is not a valid date."),
    "languages_invalid": QT_TRANSLATE_NOOP("Messages", "Choose at least one language."),
    "text_too_long": QT_TRANSLATE_NOOP(
        "Messages", "The reference number or title is too long."),
    "no_files": QT_TRANSLATE_NOOP("Messages", "Add at least one scan to import."),
    "file_missing": QT_TRANSLATE_NOOP(
        "Messages", "The file {name} cannot be found. Was it moved, or is the USB drive "
        "unplugged?"),
    "file_unsupported": QT_TRANSLATE_NOOP(
        "Messages",
        "{name} is not a supported scan. Use JPG, PNG, TIFF, WebP or PDF files."),
    "file_unreadable": QT_TRANSLATE_NOOP(
        "Messages", "A scan could not be opened. The file may be damaged; scan the page "
        "again."),
    "scan_unreadable": QT_TRANSLATE_NOOP(
        "Messages", "{name} could not be opened. The file may be damaged, or it is a PDF "
        "protected with a password. Scan the pages again, or save the PDF without a "
        "password."),
    "note_required": QT_TRANSLATE_NOOP(
        "Messages", "Write a short note so the encoder knows what to fix."),
    "doc_converter_missing": QT_TRANSLATE_NOOP(
        "Messages", "Saving as .doc needs Microsoft Word or LibreOffice, and neither is "
        "installed on this computer. Use .docx instead."),
    "mirror_unavailable": QT_TRANSLATE_NOOP(
        "Messages", "A mirror copy is made from the page pictures saved when the record "
        "was read, and some of them are missing. Read the record again, or export the "
        "flowing text."),
    "pdf_needs_mirror": QT_TRANSLATE_NOOP(
        "Messages", "A PDF is written of a mirror copy only. Choose Mirror copy, or untick "
        "PDF."),
    "pdfa_needs_approval": QT_TRANSLATE_NOOP(
        "Messages", "The archive PDF is made of approved records only. Approve the record "
        "first, or untick Archive PDF."),
    "archive_pdf_unavailable": QT_TRANSLATE_NOOP(
        "Messages", "The archive PDF is made from the page pictures saved when the record "
        "was read, and some of them are missing. Read the record again."),
    "redaction_no_marks": QT_TRANSLATE_NOOP(
        "Messages", "Nothing is marked to black out yet. Mark words or areas, or use Find, "
        "then save the marks."),
    "redaction_changed": QT_TRANSLATE_NOOP(
        "Messages", "The pages or marks of this record were changed meanwhile. Close this "
        "window and open it again."),
    "redaction_needs_approval": QT_TRANSLATE_NOOP(
        "Messages", "A redacted copy is made of approved records only. Approve the record "
        "first."),
    "redaction_marks_stale": QT_TRANSLATE_NOOP(
        "Messages", "Page(s) {pages} were read again after they were marked, and their "
        "pictures changed: the black boxes may no longer cover what they were drawn over. "
        "Open Redacted copy, look at the boxes on those pages, then click Boxes checked."),
    "list_too_long": QT_TRANSLATE_NOOP(
        "Messages", "A list can hold at most {maximum} lines."),
    "line_too_long": QT_TRANSLATE_NOOP(
        "Messages", "Each line of a list can be at most {maximum} characters long."),
    "pages_reread_edits": QT_TRANSLATE_NOOP(
        "Messages", "The pages you turned or split are read again, and their text is replaced "
        "by the new reading. Changes made to that text stay in the record's history. The "
        "other pages keep their text. Read these pages again?"),
    "pages_changed": QT_TRANSLATE_NOOP(
        "Messages", "The pages of this record were changed on another computer. Close this "
        "window and open the pages again."),
    "pages_keep_one": QT_TRANSLATE_NOOP(
        "Messages", "A record needs at least one page. Put a page back, or delete the "
        "record instead."),
    "watch_folder_missing": QT_TRANSLATE_NOOP(
        "Messages", "The scanner folder was not found. Choose a folder that exists, or "
        "clear the setting."),
    "watch_folder_in_archive": QT_TRANSLATE_NOOP(
        "Messages", "The scanner folder cannot be inside the archive folder. Choose the "
        "folder the scanner saves to."),
    "layout_unknown": QT_TRANSLATE_NOOP(
        "Messages", "Choose a page layout for the Word file: flowing text or mirror copy."),
    "threshold_range": QT_TRANSLATE_NOOP(
        "Messages", "The confidence threshold must be between 0 and 100."),
    "workers_range": QT_TRANSLATE_NOOP(
        "Messages", "The number of workers must be between 1 and {maximum}."),
    "original_changed": QT_TRANSLATE_NOOP(
        "Messages", "The archived copy of the original scan has changed since it was "
        "imported. Do not use this record, and tell your Administrator."),
    "engine_missing": QT_TRANSLATE_NOOP(
        "Messages", "The text-reading component (Tesseract) or its language files are "
        "missing. Ask your Administrator to reinstall ArchiveScan OCR."),
    "out_of_memory": QT_TRANSLATE_NOOP(
        "Messages", "The computer ran out of memory reading this scan. Close other "
        "programs or turn on Energy saver, then click Retry."),
    "disk_error": QT_TRANSLATE_NOOP(
        "Messages", "The archive folder could not be written. Check that the drive is "
        "connected and not full, then try again."),
    "ocr_failed": QT_TRANSLATE_NOOP(
        "Messages", "The text could not be read from this scan. Check the scan quality, "
        "then click Retry."),
    "archive_unavailable": QT_TRANSLATE_NOOP(
        "Messages", "The archive folder could not be opened: {path}. Check that the drive "
        "is connected, or choose another folder."),
    "ai_cores_range": QT_TRANSLATE_NOOP(
        "Messages", "Processor cores for the language model must be between 0 (automatic) "
        "and {maximum}."),
    "model_disabled": QT_TRANSLATE_NOOP(
        "Messages", "The language model is switched off in Settings."),
    "energy_saver": QT_TRANSLATE_NOOP(
        "Messages", "Energy saver is on, so the language model is not used."),
    "model_missing": QT_TRANSLATE_NOOP(
        "Messages", "The AI correction pack is not installed on this computer."),
    "low_memory_pc": QT_TRANSLATE_NOOP(
        "Messages", "This computer has less than 6 GB of memory, so the language model is "
        "not used."),
    "low_memory": QT_TRANSLATE_NOOP(
        "Messages", "Less than 1.5 GB of memory is free, so the language model is not "
        "started. Close other programs to free memory."),
    "model_slow": QT_TRANSLATE_NOOP(
        "Messages", "The language model was too slow on this computer, so it is off until "
        "ArchiveScan OCR is restarted."),
    "model_load_failed": QT_TRANSLATE_NOOP(
        "Messages", "The language model could not be started on this computer. Ask your "
        "Administrator to reinstall ArchiveScan OCR with the AI correction pack."),
    "model_failed": QT_TRANSLATE_NOOP(
        "Messages", "The language model stopped working several times, so it is off until "
        "ArchiveScan OCR is restarted."),
    "trial_ended": QT_TRANSLATE_NOOP(
        "Messages", "The 30-day trial has ended, so new scans cannot be imported or read. "
        "Every record already here can still be opened, checked, approved and exported. "
        "To continue, install a licence (Help > Licence)."),
    "licence_ended": QT_TRANSLATE_NOOP(
        "Messages", "The licence for this computer has ended, so new scans cannot be "
        "imported or read. Every record already here can still be opened, checked, "
        "approved and exported. Install the renewed licence (Help > Licence)."),
    "licence_damaged": QT_TRANSLATE_NOOP(
        "Messages", "This file is not an ArchiveScan licence, or it was changed after it "
        "was made. Use the licence file exactly as you received it."),
    "licence_signature": QT_TRANSLATE_NOOP(
        "Messages", "This licence file was changed after it was made, so it cannot be "
        "used. Use the licence file exactly as you received it."),
    "licence_unknown_key": QT_TRANSLATE_NOOP(
        "Messages", "This licence was not made for this version of ArchiveScan OCR. Ask "
        "your supplier for a new licence file, or install the latest version."),
    "licence_too_new": QT_TRANSLATE_NOOP(
        "Messages", "This licence was made for a newer version of ArchiveScan OCR. Install "
        "the latest version, then open the licence again."),
    "licence_other_pc": QT_TRANSLATE_NOOP(
        "Messages", "This licence is for other computers. Send this computer's machine "
        "code, {machine}, to your supplier and ask for a licence that includes it."),
    "licence_unreadable": QT_TRANSLATE_NOOP(
        "Messages", "The file {name} could not be opened. Check that it is a licence file "
        "and that the USB drive is still plugged in."),
    "unexpected": QT_TRANSLATE_NOOP(
        "Messages", "Something went wrong. Try again. If it happens again, send the log "
        "file to your Administrator (Help > Open log folder)."),
}

STATUS_LABELS: dict[RecordStatus, str] = {
    RecordStatus.IMPORTED: QT_TRANSLATE_NOOP("Status", "Imported"),
    RecordStatus.PROCESSING: QT_TRANSLATE_NOOP("Status", "Processing"),
    RecordStatus.NEEDS_REVIEW: QT_TRANSLATE_NOOP("Status", "Needs review"),
    RecordStatus.RETURNED: QT_TRANSLATE_NOOP("Status", "Returned"),
    RecordStatus.APPROVED: QT_TRANSLATE_NOOP("Status", "Approved"),
    RecordStatus.ARCHIVED: QT_TRANSLATE_NOOP("Status", "Archived"),
    RecordStatus.FAILED: QT_TRANSLATE_NOOP("Status", "Failed"),
}

# Status text and badge backgrounds: at least 4.5:1 against white and the selected-row fill.
STATUS_COLORS: dict[RecordStatus, str] = {
    RecordStatus.IMPORTED: "#5A5168",
    RecordStatus.PROCESSING: "#14568C",
    RecordStatus.NEEDS_REVIEW: "#7F4E00",
    RecordStatus.RETURNED: "#A3271B",
    RecordStatus.APPROVED: "#17613A",
    RecordStatus.ARCHIVED: "#0C5F6B",
    RecordStatus.FAILED: "#8E1B1B",
}

ROLE_LABELS: dict[Role, str] = {
    Role.ENCODER: QT_TRANSLATE_NOOP("Roles", "Encoder"),
    Role.REVIEWER: QT_TRANSLATE_NOOP("Roles", "Reviewer"),
    Role.ADMIN: QT_TRANSLATE_NOOP("Roles", "Administrator"),
}


def _tr(context: str, text: str) -> str:
    return QCoreApplication.translate(context, text)


def message_for(code: str, **params: object) -> str:
    """Translated message for an error code, with ``{placeholders}`` filled in."""
    text = _tr(CTX, MESSAGES.get(code, MESSAGES["unexpected"]))
    try:
        return text.format(**params)
    except (KeyError, IndexError, ValueError):
        return text


def local_time(iso_text: str | None, with_date: bool = True) -> str:
    """UTC ISO timestamp -> this PC's local time (Philippine time on office PCs)."""
    if not iso_text:
        return ""
    try:
        moment = dt.datetime.fromisoformat(iso_text).astimezone()
    except ValueError:
        return iso_text
    return moment.strftime("%Y-%m-%d %H:%M" if with_date else "%H:%M")


def friendly_error(exc: BaseException) -> str:
    """Plain-language text for any exception raised by a service."""
    if isinstance(exc, ServiceError):
        params = dict(exc.params)
        if exc.code == "auth_locked":
            params["time"] = local_time(str(params.get("until", "")), with_date=False)
        text = message_for(exc.code, **params)
        if exc.code == "auth_invalid" and "remaining" in params:
            text += " " + message_for("auth_remaining", remaining=params["remaining"])
        return text
    if isinstance(exc, (OSError, sqlite3.OperationalError)):
        return message_for("disk_error")
    return message_for("unexpected")


def status_label(status: RecordStatus | str) -> str:
    """Translated status name."""
    return _tr("Status", STATUS_LABELS[RecordStatus(status)])


def role_label(role: Role | str) -> str:
    """Translated role name."""
    return _tr("Roles", ROLE_LABELS[Role(role)])


def show_error(parent: QWidget | None, exc: BaseException, title: str | None = None) -> None:
    """Log the exception (without user data) and show a friendly message box."""
    if not isinstance(exc, ServiceError):
        log.error("Unexpected error shown to user: %s", describe(exc))
    QMessageBox.warning(parent, title or _tr(CTX, "ArchiveScan OCR"), friendly_error(exc))
