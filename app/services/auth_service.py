"""Local accounts: Argon2 password hashes, lockout, idle timeout and role permissions."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from enum import StrEnum

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.data.db import Database
from app.data.models import Role, User
from app.services.audit import AuditAction, write_audit
from app.services.common import Clock, iso, new_uuid, parse_iso, utcnow, write_outbox
from app.services.errors import (
    AuthError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)

MAX_FAILED_ATTEMPTS = 5
LOCKOUT = dt.timedelta(minutes=15)
IDLE_TIMEOUT = dt.timedelta(minutes=15)
MIN_PASSWORD_LENGTH = 8
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")


class Permission(StrEnum):
    """Things a role may do."""

    IMPORT = "import"
    EDIT = "edit"
    SUBMIT = "submit"
    APPROVE = "approve"
    REOPEN = "reopen"
    EXPORT = "export"
    DELETE = "delete"
    MANAGE_USERS = "manage_users"
    MANAGE_SETTINGS = "manage_settings"
    VIEW_AUDIT = "view_audit"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ENCODER: frozenset({Permission.IMPORT, Permission.EDIT, Permission.SUBMIT,
                             Permission.EXPORT}),
    Role.REVIEWER: frozenset({Permission.IMPORT, Permission.EDIT, Permission.SUBMIT,
                              Permission.APPROVE, Permission.REOPEN, Permission.EXPORT}),
    Role.ADMIN: frozenset(Permission),
}


def can(user: User | None, permission: Permission) -> bool:
    """True when the user is active and the role grants the permission."""
    return bool(user and user.active and permission in ROLE_PERMISSIONS[user.role])


def require(user: User | None, permission: Permission) -> User:
    """Raise PermissionDeniedError unless :func:`can`; returns the user."""
    if user is None or not can(user, permission):
        raise PermissionDeniedError(permission=str(permission))
    return user


@dataclass
class IdleTimer:
    """Tracks the last user activity; the UI locks the session when it expires."""

    timeout: dt.timedelta = IDLE_TIMEOUT
    last_activity: dt.datetime | None = None

    def touch(self, now: dt.datetime | None = None) -> None:
        """Record activity."""
        self.last_activity = now or utcnow()

    def expired(self, now: dt.datetime | None = None) -> bool:
        """True when no activity for longer than ``timeout``."""
        if self.last_activity is None:
            return False
        return (now or utcnow()) - self.last_activity >= self.timeout


def validate_password(password: str) -> None:
    """Minimum rules: 8+ characters, not only digits."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError("password_too_short", minimum=MIN_PASSWORD_LENGTH)
    if password.isdigit():
        raise ValidationError("password_only_digits")


class AuthService:
    """Create users, sign in, lock out and manage roles."""

    def __init__(self, db: Database, clock: Clock = utcnow) -> None:
        self.db = db
        self.clock = clock
        self.hasher = PasswordHasher()
        self._dummy_hash = self.hasher.hash("timing-equaliser")

    # ----------------------------------------------------------------- queries
    def has_users(self) -> bool:
        """True once the first administrator exists."""
        with self.db.read() as conn:
            return conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

    def list_users(self) -> list[User]:
        """All accounts, by username."""
        with self.db.read() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY username COLLATE NOCASE")
            return [User.from_row(r) for r in rows]

    def get_user(self, user_id: int) -> User:
        """One account by id."""
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise NotFoundError(entity="user")
        return User.from_row(row)

    def is_locked(self, user: User) -> bool:
        """True while a lockout is in force."""
        return bool(user.locked_until and parse_iso(user.locked_until) > self.clock())

    # ----------------------------------------------------------------- creation
    def create_first_admin(self, username: str, full_name: str, password: str) -> User:
        """Create the administrator on first run. Refused once any account exists."""
        if self.has_users():
            raise PermissionDeniedError("first_admin_exists")
        return self._insert_user(None, username, full_name, Role.ADMIN, password)

    def create_user(self, actor: User, username: str, full_name: str, role: Role,
                    password: str) -> User:
        """Administrator creates an account; the user must change the password at first sign-in."""
        require(actor, Permission.MANAGE_USERS)
        return self._insert_user(actor, username, full_name, role, password, must_change=True)

    def _insert_user(self, actor: User | None, username: str, full_name: str, role: Role,
                     password: str, must_change: bool = False) -> User:
        username = username.strip()
        if not USERNAME_RE.match(username):
            raise ValidationError("username_invalid")
        validate_password(password)
        now = iso(self.clock())
        with self.db.transaction() as conn:
            if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                raise ValidationError("username_taken")
            uid = new_uuid()
            cur = conn.execute(
                "INSERT INTO users (uuid, username, full_name, role, password_hash,"
                " must_change_password, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (uid, username, full_name.strip(), str(role), self.hasher.hash(password),
                 int(must_change), now, now))
            write_audit(conn, actor, AuditAction.USER_CREATE, "user", uid,
                        {"username": username, "role": str(role)}, at=now)
            write_outbox(conn, "user", uid, 1, "insert",
                         {"username": username, "role": str(role)}, now)
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return User.from_row(row)

    # ----------------------------------------------------------------- sign-in
    def authenticate(self, username: str, password: str) -> User:
        """Check a password. Five failures lock the account for 15 minutes.

        Failure bookkeeping (attempt counter, lockout, audit line) is committed before the
        AuthError is raised, so it is never rolled back.
        """
        now = self.clock()
        failure: AuthError | None = None
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?",
                               (username.strip(),)).fetchone()
            if row is None:
                self._verify(self._dummy_hash, password)
                write_audit(conn, None, AuditAction.LOGIN_FAILED, details={"reason": "unknown"},
                            at=iso(now))
                failure = AuthError("auth_invalid")
            else:
                user = User.from_row(row)
                failure = self._check_login(conn, user, row["password_hash"], password, now)
                if failure is None:
                    row = conn.execute("SELECT * FROM users WHERE id = ?", (user.id,)).fetchone()
        if failure is not None:
            raise failure
        return User.from_row(row)

    def _check_login(self, conn, user: User, password_hash: str, password: str,
                     now: dt.datetime) -> AuthError | None:
        """Apply one sign-in attempt inside a transaction; return the error to raise, if any."""
        stamp = iso(now)
        if not user.active:
            write_audit(conn, user, AuditAction.LOGIN_FAILED, "user", user.uuid,
                        {"reason": "inactive"}, at=stamp)
            return AuthError("auth_inactive")
        if self.is_locked(user):
            write_audit(conn, user, AuditAction.LOGIN_FAILED, "user", user.uuid,
                        {"reason": "locked"}, at=stamp)
            return AuthError("auth_locked", until=user.locked_until)
        if not self._verify(password_hash, password):
            attempts = user.failed_attempts + 1
            if attempts >= MAX_FAILED_ATTEMPTS:
                until = iso(now + LOCKOUT)
                conn.execute("UPDATE users SET failed_attempts = 0, locked_until = ?,"
                             " updated_at = ? WHERE id = ?", (until, stamp, user.id))
                write_audit(conn, user, AuditAction.LOCKOUT, "user", user.uuid,
                            {"until": until}, at=stamp)
                return AuthError("auth_locked", until=until)
            conn.execute("UPDATE users SET failed_attempts = ?, updated_at = ? WHERE id = ?",
                         (attempts, stamp, user.id))
            write_audit(conn, user, AuditAction.LOGIN_FAILED, "user", user.uuid,
                        {"reason": "password", "attempt": attempts}, at=stamp)
            return AuthError("auth_invalid", remaining=MAX_FAILED_ATTEMPTS - attempts)
        new_hash = (self.hasher.hash(password)
                    if self.hasher.check_needs_rehash(password_hash) else None)
        conn.execute(
            "UPDATE users SET failed_attempts = 0, locked_until = NULL, last_login_at = ?,"
            " password_hash = COALESCE(?, password_hash), updated_at = ? WHERE id = ?",
            (stamp, new_hash, stamp, user.id))
        write_audit(conn, user, AuditAction.LOGIN, "user", user.uuid, at=stamp)
        return None

    def _verify(self, password_hash: str, password: str) -> bool:
        try:
            return self.hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def record_logout(self, user: User, idle: bool = False) -> None:
        """Audit a sign-out (or an idle lock)."""
        with self.db.transaction() as conn:
            write_audit(conn, user, AuditAction.IDLE_LOCK if idle else AuditAction.LOGOUT,
                        "user", user.uuid, at=iso(self.clock()))

    # ----------------------------------------------------------------- changes
    def change_password(self, user: User, old_password: str, new_password: str) -> User:
        """User changes their own password (old one required)."""
        with self.db.read() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE id = ?",
                               (user.id,)).fetchone()
        if row is None or not self._verify(row["password_hash"], old_password):
            raise AuthError("auth_invalid")
        if old_password == new_password:
            raise ValidationError("password_unchanged")
        return self._set_password(user, user, new_password, must_change=False,
                                  action=AuditAction.PASSWORD_CHANGE)

    def reset_password(self, actor: User, user_id: int, new_password: str) -> User:
        """Administrator sets a temporary password; the user must change it at next sign-in."""
        require(actor, Permission.MANAGE_USERS)
        return self._set_password(actor, self.get_user(user_id), new_password, must_change=True,
                                  action=AuditAction.PASSWORD_RESET)

    def _set_password(self, actor: User, target: User, password: str, must_change: bool,
                      action: str) -> User:
        validate_password(password)
        now = iso(self.clock())
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ?, must_change_password = ?, failed_attempts = 0,"
                " locked_until = NULL, version = version + 1, updated_at = ? WHERE id = ?",
                (self.hasher.hash(password), int(must_change), now, target.id))
            write_audit(conn, actor, action, "user", target.uuid,
                        {"username": target.username}, at=now)
            write_outbox(conn, "user", target.uuid, target.version + 1, "update",
                         {"username": target.username, "password_changed": True}, now)
        return self.get_user(target.id)

    def update_user(self, actor: User, user_id: int, *, full_name: str | None = None,
                    role: Role | None = None, active: bool | None = None,
                    unlock: bool = False) -> User:
        """Change name, role, active flag or clear a lockout. Keeps at least one active admin."""
        require(actor, Permission.MANAGE_USERS)
        target = self.get_user(user_id)
        losing_admin = target.role == Role.ADMIN and target.active and (
            (role is not None and role != Role.ADMIN) or active is False)
        now = iso(self.clock())
        with self.db.transaction() as conn:
            if losing_admin:
                admins = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'"
                                      " AND active = 1").fetchone()[0]
                if admins <= 1:
                    raise ValidationError("last_admin")
            changes: dict[str, object] = {}
            if full_name is not None:
                changes["full_name"] = full_name.strip()
            if role is not None:
                changes["role"] = str(role)
            if active is not None:
                changes["active"] = int(active)
            if unlock:
                changes["locked_until"] = None
                changes["failed_attempts"] = 0
            if not changes:
                return target
            sets = ", ".join(f"{k} = ?" for k in changes)
            conn.execute(f"UPDATE users SET {sets}, version = version + 1, updated_at = ?"
                         " WHERE id = ?", (*changes.values(), now, target.id))
            safe = {k: v for k, v in changes.items() if k != "full_name"}
            write_audit(conn, actor, AuditAction.USER_UPDATE, "user", target.uuid,
                        {"username": target.username, **safe}, at=now)
            write_outbox(conn, "user", target.uuid, target.version + 1, "update",
                         {"username": target.username, **safe}, now)
        return self.get_user(target.id)
