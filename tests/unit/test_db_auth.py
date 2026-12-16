"""Database (migrations, WAL, FTS5, append-only audit) and local accounts."""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

import pytest

from app.data.db import Database
from app.data.models import Role
from app.services.audit import list_audit
from app.services.auth_service import (
    LOCKOUT,
    MAX_FAILED_ATTEMPTS,
    AuthService,
    IdleTimer,
    Permission,
    can,
    require,
)
from app.services.errors import AuthError, PermissionDeniedError, ValidationError
from app.services.settings_service import AppSettings, SettingsService

TABLES = {"records", "pages", "ocr_results", "versions", "records_fts", "users", "audit_log",
          "settings", "outbox", "schema_version", "redactions", "licences",
          "checking_sessions"}


@pytest.fixture
def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "a.db")
    database.migrate()
    return database


class Clock:
    def __init__(self) -> None:
        self.now = dt.datetime(2026, 1, 5, 8, 0, tzinfo=dt.UTC)

    def __call__(self) -> dt.datetime:
        return self.now


def test_migration_creates_schema_in_wal_mode(db: Database) -> None:
    with db.read() as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert names >= TABLES
    assert db.journal_mode() == "wal"
    assert db.schema_version() == 7
    assert db.migrate() == 7  # idempotent
    assert db.integrity_ok()


def test_every_synced_table_has_uuid_and_version(db: Database) -> None:
    with db.read() as conn:
        for table in ("records", "pages", "ocr_results", "versions", "users", "audit_log",
                      "redactions"):
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            assert {"uuid", "version"} <= cols, table


def test_audit_log_is_append_only(db: Database) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO audit_log (uuid, at, action) VALUES ('u1', 'now', 'test')")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"), db.transaction() as conn:
        conn.execute("UPDATE audit_log SET action = 'changed'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"), db.transaction() as conn:
        conn.execute("DELETE FROM audit_log")
    assert list_audit(db)[0].action == "test"


def test_transaction_rolls_back_on_error(db: Database) -> None:
    with pytest.raises(RuntimeError), db.transaction() as conn:
        conn.execute("INSERT INTO settings (key, value, updated_at) VALUES ('k', '1', 'now')")
        raise RuntimeError("boom")
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0


def test_first_admin_then_sign_in(db: Database) -> None:
    auth = AuthService(db)
    assert not auth.has_users()
    admin = auth.create_first_admin("admin", "Admin", "Correct-horse-1")
    assert admin.role == Role.ADMIN
    with pytest.raises(PermissionDeniedError):
        auth.create_first_admin("second", "", "Correct-horse-2")
    with db.read() as conn:
        stored = conn.execute("SELECT password_hash FROM users").fetchone()[0]
    assert stored.startswith("$argon2id$") and "Correct-horse-1" not in stored
    assert auth.authenticate("ADMIN", "Correct-horse-1").last_login_at is not None


def test_lockout_after_five_failures_and_release_after_15_minutes(db: Database) -> None:
    clock = Clock()
    auth = AuthService(db, clock=clock)
    auth.create_first_admin("admin", "", "Correct-horse-1")
    for attempt in range(1, MAX_FAILED_ATTEMPTS):
        with pytest.raises(AuthError) as err:
            auth.authenticate("admin", "wrong")
        assert err.value.code == "auth_invalid"
        assert err.value.params["remaining"] == MAX_FAILED_ATTEMPTS - attempt
    with pytest.raises(AuthError) as err:
        auth.authenticate("admin", "wrong")
    assert err.value.code == "auth_locked"
    with pytest.raises(AuthError) as err:  # right password, still locked
        auth.authenticate("admin", "Correct-horse-1")
    assert err.value.code == "auth_locked"
    clock.now += LOCKOUT + dt.timedelta(seconds=1)
    assert auth.authenticate("admin", "Correct-horse-1").failed_attempts == 0
    actions = [e.action for e in list_audit(db)]
    assert "lockout" in actions and actions.count("login_failed") >= MAX_FAILED_ATTEMPTS
    assert all("Correct-horse" not in str(e.details) for e in list_audit(db))


def test_unknown_user_and_inactive_user(db: Database) -> None:
    auth = AuthService(db)
    admin = auth.create_first_admin("admin", "", "Correct-horse-1")
    user = auth.create_user(admin, "clerk", "", Role.ENCODER, "Clerk-pass-1")
    with pytest.raises(AuthError):
        auth.authenticate("nobody", "x")
    auth.update_user(admin, user.id, active=False)
    with pytest.raises(AuthError) as err:
        auth.authenticate("clerk", "Clerk-pass-1")
    assert err.value.code == "auth_inactive"


def test_new_user_must_change_password(db: Database) -> None:
    auth = AuthService(db)
    admin = auth.create_first_admin("admin", "", "Correct-horse-1")
    user = auth.create_user(admin, "clerk", "Clerk", Role.ENCODER, "Temp-pass-1")
    assert user.must_change_password
    with pytest.raises(ValidationError):
        auth.change_password(user, "Temp-pass-1", "short")
    changed = auth.change_password(user, "Temp-pass-1", "Better-pass-2")
    assert not changed.must_change_password
    assert auth.authenticate("clerk", "Better-pass-2").id == user.id


def test_admin_can_unlock_and_reset(db: Database) -> None:
    auth = AuthService(db)
    admin = auth.create_first_admin("admin", "", "Correct-horse-1")
    user = auth.create_user(admin, "clerk", "", Role.ENCODER, "Temp-pass-1")
    for _ in range(MAX_FAILED_ATTEMPTS):
        with pytest.raises(AuthError):
            auth.authenticate("clerk", "bad")
    assert auth.is_locked(auth.get_user(user.id))
    assert not auth.is_locked(auth.update_user(admin, user.id, unlock=True))
    auth.reset_password(admin, user.id, "Reset-pass-9")
    assert auth.authenticate("clerk", "Reset-pass-9").must_change_password


def test_last_admin_cannot_be_removed(db: Database) -> None:
    auth = AuthService(db)
    admin = auth.create_first_admin("admin", "", "Correct-horse-1")
    with pytest.raises(ValidationError):
        auth.update_user(admin, admin.id, role=Role.REVIEWER)
    with pytest.raises(ValidationError):
        auth.update_user(admin, admin.id, active=False)


def test_role_permissions(db: Database) -> None:
    auth = AuthService(db)
    admin = auth.create_first_admin("admin", "", "Correct-horse-1")
    encoder = auth.create_user(admin, "enc", "", Role.ENCODER, "Encoder-pass-1")
    reviewer = auth.create_user(admin, "rev", "", Role.REVIEWER, "Review-pass-1")
    assert can(encoder, Permission.SUBMIT) and not can(encoder, Permission.APPROVE)
    assert can(reviewer, Permission.APPROVE) and not can(reviewer, Permission.MANAGE_USERS)
    assert all(can(admin, p) for p in Permission)
    with pytest.raises(PermissionDeniedError):
        require(encoder, Permission.DELETE)
    with pytest.raises(PermissionDeniedError):
        auth.create_user(encoder, "x1x", "", Role.ADMIN, "Whatever-1")


def test_idle_timer_expires_after_15_minutes() -> None:
    timer = IdleTimer()
    start = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    timer.touch(start)
    assert not timer.expired(start + dt.timedelta(minutes=14, seconds=59))
    assert timer.expired(start + dt.timedelta(minutes=15))


def test_settings_round_trip_and_validation(db: Database) -> None:
    auth = AuthService(db)
    admin = auth.create_first_admin("admin", "", "Correct-horse-1")
    service = SettingsService(db)
    assert service.load() == AppSettings()
    saved = AppSettings(languages="eng+ceb", confidence_threshold=60, workers=3,
                        energy_saver=True, deskew=False)
    service.save(admin, saved)
    loaded = service.load()
    assert loaded == saved and loaded.effective_workers == 1
    assert not loaded.preprocess_options().deskew
    with pytest.raises(ValidationError):
        service.save(admin, AppSettings(confidence_threshold=120))
    assert any(e.action == "settings_change" for e in list_audit(db))
