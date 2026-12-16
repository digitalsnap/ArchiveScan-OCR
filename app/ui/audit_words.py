"""Audit log entries in plain words: what was done, and its details, without codes.

An entry can come from a newer or older version of the program: a detail that is not known
here is left out, and :func:`raw_details` still shows everything as it was stored.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication

from app.data.models import AuditEntry, Role
from app.services.audit import AuditAction
from app.ui.messages import local_time, message_for, role_label

CTX = "Audit"
ACTION_LABELS = {
    AuditAction.IMPORT: QT_TRANSLATE_NOOP("Audit", "Imported"),
    AuditAction.OCR_COMPLETE: QT_TRANSLATE_NOOP("Audit", "Text read"),
    AuditAction.OCR_FAILED: QT_TRANSLATE_NOOP("Audit", "Reading failed"),
    AuditAction.RETRY: QT_TRANSLATE_NOOP("Audit", "Retry"),
    AuditAction.RECOVER: QT_TRANSLATE_NOOP("Audit", "Resumed after restart"),
    AuditAction.METADATA: QT_TRANSLATE_NOOP("Audit", "Details changed"),
    AuditAction.EDIT: QT_TRANSLATE_NOOP("Audit", "Text saved"),
    AuditAction.SUBMIT: QT_TRANSLATE_NOOP("Audit", "Submitted"),
    AuditAction.APPROVE: QT_TRANSLATE_NOOP("Audit", "Approved"),
    AuditAction.RETURN: QT_TRANSLATE_NOOP("Audit", "Returned"),
    AuditAction.REOPEN: QT_TRANSLATE_NOOP("Audit", "Reopened"),
    AuditAction.EXPORT: QT_TRANSLATE_NOOP("Audit", "Exported"),
    AuditAction.ARCHIVE: QT_TRANSLATE_NOOP("Audit", "Archived"),
    AuditAction.DELETE: QT_TRANSLATE_NOOP("Audit", "Removed"),
    AuditAction.LOGIN: QT_TRANSLATE_NOOP("Audit", "Signed in"),
    AuditAction.LOGIN_FAILED: QT_TRANSLATE_NOOP("Audit", "Sign-in failed"),
    AuditAction.LOCKOUT: QT_TRANSLATE_NOOP("Audit", "Account locked"),
    AuditAction.LOGOUT: QT_TRANSLATE_NOOP("Audit", "Signed out"),
    AuditAction.IDLE_LOCK: QT_TRANSLATE_NOOP("Audit", "Locked (no activity)"),
    AuditAction.USER_CREATE: QT_TRANSLATE_NOOP("Audit", "User added"),
    AuditAction.USER_UPDATE: QT_TRANSLATE_NOOP("Audit", "User changed"),
    AuditAction.PASSWORD_CHANGE: QT_TRANSLATE_NOOP("Audit", "Password changed"),
    AuditAction.PASSWORD_RESET: QT_TRANSLATE_NOOP("Audit", "Password reset"),
    AuditAction.SETTINGS_CHANGE: QT_TRANSLATE_NOOP("Audit", "Settings changed"),
    AuditAction.AI_CORRECT: QT_TRANSLATE_NOOP("Audit", "Corrected automatically"),
    AuditAction.PAGES: QT_TRANSLATE_NOOP("Audit", "Pages changed"),
    AuditAction.REDACT: QT_TRANSLATE_NOOP("Audit", "Redaction marks changed"),
    AuditAction.LICENCE_INSTALL: QT_TRANSLATE_NOOP("Audit", "Licence installed"),
}
FIELD_LABELS = {  # what can change in a record's details
    "ref_no": QT_TRANSLATE_NOOP("Audit", "reference number"),
    "title": QT_TRANSLATE_NOOP("Audit", "title"),
    "doc_type": QT_TRANSLATE_NOOP("Audit", "document type"),
    "office": QT_TRANSLATE_NOOP("Audit", "office"),
    "doc_date": QT_TRANSLATE_NOOP("Audit", "document date"),
    "tags": QT_TRANSLATE_NOOP("Audit", "tags"),
    "language": QT_TRANSLATE_NOOP("Audit", "language")}
FORMAT_LABELS = {"docx": "Word", "doc": "Word (.doc)", "pdf": "PDF", "pdfa": "PDF/A", "txt": "TXT",
                 "redacted_docx": "Word", "redacted_pdf": "PDF"}
LOGIN_REASONS = {
    "unknown": QT_TRANSLATE_NOOP("Audit", "no such username"),
    "inactive": QT_TRANSLATE_NOOP("Audit", "the account is switched off"),
    "locked": QT_TRANSLATE_NOOP("Audit", "the account is locked"),
    "password": QT_TRANSLATE_NOOP("Audit", "wrong password")}
SETTING_LABELS = {
    "languages": QT_TRANSLATE_NOOP("Audit", "default language"),
    "confidence_threshold": QT_TRANSLATE_NOOP("Audit", "words to highlight"),
    "workers": QT_TRANSLATE_NOOP("Audit", "records read at the same time"),
    "energy_saver": QT_TRANSLATE_NOOP("Audit", "energy saver"),
    "auto_correct": QT_TRANSLATE_NOOP("Audit", "automatic correction"),
    "ai_model": QT_TRANSLATE_NOOP("Audit", "language model"),
    "ai_cores": QT_TRANSLATE_NOOP("Audit", "processor cores"),
    "office_words": QT_TRANSLATE_NOOP("Audit", "office word list"),
    "redact_terms": QT_TRANSLATE_NOOP("Audit", "names to black out")}
# number in the details -> words; left out when it is zero
COUNTS = {
    AuditAction.IMPORT: (
        ("files", QT_TRANSLATE_NOOP("Audit", "{n} file(s)")),
        ("pages", QT_TRANSLATE_NOOP("Audit", "{n} page(s)")),
        ("low_dpi_pages", QT_TRANSLATE_NOOP("Audit", "{n} page(s) of low resolution"))),
    AuditAction.OCR_COMPLETE: (
        ("pages_read", QT_TRANSLATE_NOOP("Audit", "{n} page(s) read again")),
        ("weak_words", QT_TRANSLATE_NOOP("Audit", "{n} word(s) to check")),
        ("blank_pages", QT_TRANSLATE_NOOP("Audit", "{n} blank page(s)"))),
    AuditAction.EDIT: (
        ("version_no", QT_TRANSLATE_NOOP("Audit", "version {n}")),
        ("weak_remaining", QT_TRANSLATE_NOOP("Audit", "{n} word(s) still to check"))),
    AuditAction.AI_CORRECT: (
        ("left_to_check", QT_TRANSLATE_NOOP("Audit", "{n} word(s) still to check")),),
    AuditAction.PAGES: (
        ("moved", QT_TRANSLATE_NOOP("Audit", "{n} page(s) moved")),
        ("turned", QT_TRANSLATE_NOOP("Audit", "{n} page(s) turned")),
        ("split", QT_TRANSLATE_NOOP("Audit", "{n} page(s) split")),
        ("joined", QT_TRANSLATE_NOOP("Audit", "{n} page(s) joined")),
        ("removed", QT_TRANSLATE_NOOP("Audit", "{n} page(s) taken out")),
        ("restored", QT_TRANSLATE_NOOP("Audit", "{n} page(s) put back")),
        ("read_again", QT_TRANSLATE_NOOP("Audit", "{n} page(s) read again")),
        ("redactions_removed", QT_TRANSLATE_NOOP("Audit", "{n} redaction mark(s) dropped"))),
    AuditAction.REDACT: (
        ("added", QT_TRANSLATE_NOOP("Audit", "{n} mark(s) added")),
        ("removed", QT_TRANSLATE_NOOP("Audit", "{n} mark(s) taken off")),
        ("marks", QT_TRANSLATE_NOOP("Audit", "{n} mark(s) in all")),
        ("checked_again", QT_TRANSLATE_NOOP("Audit", "{n} mark(s) checked again"))),
    AuditAction.LICENCE_INSTALL: (
        ("pcs", QT_TRANSLATE_NOOP("Audit", "for {n} computer(s)")),)}


def _tr(text: str) -> str:
    return QCoreApplication.translate(CTX, text)


def action_label(action: str) -> str:
    """Translated audit action name."""
    label = ACTION_LABELS.get(action)
    return _tr(label) if label else action


def item_name(entry: AuditEntry) -> str:
    """The record or account an entry is about."""
    return str(entry.details.get("ref_no") or entry.details.get("username") or "")


def raw_details(entry: AuditEntry) -> str:
    """The details exactly as stored."""
    return json.dumps(entry.details, ensure_ascii=False) if entry.details else ""


def in_words(entry: AuditEntry) -> str:
    """An entry's details in plain words ("" when its action says it all)."""
    details = entry.details
    said = [_tr(text).format(n=details[key]) for key, text in COUNTS.get(entry.action, ())
            if isinstance(details.get(key), int) and details[key]]
    more = OTHERS.get(entry.action)
    if more is not None:
        said += more(details)
    return ", ".join(said)


def _failed(details: dict[str, object]) -> list[str]:
    return [message_for(str(details["error"]))] if details.get("error") else []


def _fields(details: dict[str, object]) -> list[str]:
    names = details.get("fields")
    return [_tr(FIELD_LABELS[n]) for n in names if n in FIELD_LABELS] \
        if isinstance(names, list) else []


def _exported(details: dict[str, object]) -> list[str]:
    formats = details.get("formats")
    said = [FORMAT_LABELS.get(str(f), str(f)) for f in formats] \
        if isinstance(formats, list) else []
    if "redacted" in details:
        said.append(_tr(QT_TRANSLATE_NOOP("Audit", "redacted copy")))
    if details.get("final") is False:
        said.append(_tr(QT_TRANSLATE_NOOP("Audit", "draft")))
    return said


def _corrected(details: dict[str, object]) -> list[str]:
    changed = sum(int(details.get(key) or 0) for key in
                  ("changed_by_dictionary", "changed_by_id_rules", "changed_by_model"))
    said = [_tr(QT_TRANSLATE_NOOP("Audit", "{n} word(s) changed")).format(n=changed)]
    return said + _failed(details)


def _sign_in(details: dict[str, object]) -> list[str]:
    reason = LOGIN_REASONS.get(str(details.get("reason")))
    return [_tr(reason)] if reason else []


def _locked(details: dict[str, object]) -> list[str]:
    return [_tr(QT_TRANSLATE_NOOP("Audit", "until {time}")).format(
        time=local_time(str(details.get("until") or "")))]


def _account(details: dict[str, object]) -> list[str]:
    said = []
    if details.get("role") in set(Role):
        said.append(role_label(str(details["role"])))
    if "active" in details:
        said.append(_tr(QT_TRANSLATE_NOOP("Audit", "switched on")) if details["active"]
                    else _tr(QT_TRANSLATE_NOOP("Audit", "switched off")))
    if "failed_attempts" in details:
        said.append(_tr(QT_TRANSLATE_NOOP("Audit", "unlocked")))
    return said


def _setting(name: str, value: object) -> str:
    """A setting and what it was set to (lists and codes are left to the tooltip)."""
    if isinstance(value, bool):
        value = _tr(QT_TRANSLATE_NOOP("Audit", "on")) if value \
            else _tr(QT_TRANSLATE_NOOP("Audit", "off"))
    return f"{name}: {value}" if isinstance(value, int | float | str) \
        and len(str(value)) <= 12 else name


def _settings(details: dict[str, object]) -> list[str]:
    said = [_setting(_tr(SETTING_LABELS[key]), value) for key, value in details.items()
            if key in SETTING_LABELS]
    if any(key not in SETTING_LABELS for key in details):
        said.append(_tr(QT_TRANSLATE_NOOP("Audit", "scan clean-up")))
    return said


def _licence(details: dict[str, object]) -> list[str]:
    return [_tr(QT_TRANSLATE_NOOP("Audit", "until {time}")).format(time=details["ends"])] \
        if details.get("ends") else []


def _imported(details: dict[str, object]) -> list[str]:
    return [_tr(QT_TRANSLATE_NOOP("Audit", "from the scanner folder"))] \
        if details.get("via") else []


OTHERS: dict[str, Callable[[dict[str, object]], list[str]]] = {
    AuditAction.IMPORT: _imported, AuditAction.OCR_FAILED: _failed,
    AuditAction.METADATA: _fields, AuditAction.EXPORT: _exported,
    AuditAction.AI_CORRECT: _corrected, AuditAction.LOGIN_FAILED: _sign_in,
    AuditAction.LOCKOUT: _locked, AuditAction.USER_CREATE: _account,
    AuditAction.USER_UPDATE: _account, AuditAction.SETTINGS_CHANGE: _settings,
    AuditAction.LICENCE_INSTALL: _licence}
