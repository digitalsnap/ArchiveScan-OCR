"""Append-only audit log (UPDATE and DELETE are blocked by triggers in the schema)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.data.db import Database
from app.data.models import AuditEntry, User
from app.services.common import iso, new_uuid, utcnow


class AuditAction:
    """Audit action names."""

    IMPORT = "import"
    OCR_COMPLETE = "ocr_complete"
    OCR_FAILED = "ocr_failed"
    AI_CORRECT = "ai_correct"
    RETRY = "retry"
    RECOVER = "recover"
    METADATA = "metadata_edit"
    EDIT = "edit"
    SUBMIT = "submit"
    APPROVE = "approve"
    RETURN = "return"
    REOPEN = "reopen"
    EXPORT = "export"
    ARCHIVE = "archive"
    DELETE = "delete"
    LOGIN = "login"
    LOGIN_FAILED = "login_failed"
    LOCKOUT = "lockout"
    LOGOUT = "logout"
    IDLE_LOCK = "idle_lock"
    USER_CREATE = "user_create"
    USER_UPDATE = "user_update"
    PASSWORD_CHANGE = "password_change"
    PASSWORD_RESET = "password_reset"
    SETTINGS_CHANGE = "settings_change"
    PAGES = "pages_change"
    REDACT = "redaction_change"
    LICENCE_INSTALL = "licence_install"


def write_audit(conn: sqlite3.Connection, actor: User | None, action: str,
                entity_type: str | None = None, entity_uuid: str | None = None,
                details: dict[str, Any] | None = None, at: str | None = None) -> None:
    """Append one audit line inside the caller's transaction. Never pass text or passwords."""
    conn.execute(
        "INSERT INTO audit_log (uuid, at, user_id, username, action, entity_type, entity_uuid,"
        " details) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (new_uuid(), at or iso(utcnow()), actor.id if actor else None,
         actor.username if actor else None, action, entity_type, entity_uuid,
         json.dumps(details or {}, ensure_ascii=False, sort_keys=True)))


def list_audit(db: Database, limit: int = 500, action: str | None = None,
               username: str | None = None, entity_uuid: str | None = None) -> list[AuditEntry]:
    """Most recent audit lines first, optionally filtered."""
    where, args = [], []
    if action:
        where.append("action = ?")
        args.append(action)
    if username:
        where.append("username = ? COLLATE NOCASE")
        args.append(username)
    if entity_uuid:
        where.append("entity_uuid = ?")
        args.append(entity_uuid)
    sql = "SELECT * FROM audit_log"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with db.read() as conn:
        return [AuditEntry.from_row(r) for r in conn.execute(sql, args)]
