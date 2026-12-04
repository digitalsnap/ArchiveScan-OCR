"""Service errors. Each carries a stable ``code`` the UI turns into plain-language text.

Messages and codes must never contain record text, names or passwords.
"""

from __future__ import annotations

from typing import Any


class ServiceError(Exception):
    """Base class: ``code`` identifies the situation, ``params`` fill the UI message."""

    code = "error"

    def __init__(self, code: str | None = None, **params: Any) -> None:
        self.code = code or self.code
        self.params = params
        super().__init__(self.code if not params else f"{self.code} {params}")


class NotFoundError(ServiceError):
    """The record, page or user does not exist (or was deleted)."""

    code = "not_found"


class PermissionDeniedError(ServiceError):
    """The signed-in role may not do this."""

    code = "permission_denied"


class InvalidStateError(ServiceError):
    """The action does not fit the record's current status."""

    code = "invalid_state"


class ValidationError(ServiceError):
    """Input failed a rule (missing reference number, weak password, ...)."""

    code = "invalid_input"


class ConflictError(ServiceError):
    """Someone else saved a newer version first."""

    code = "conflict"


class AuthError(ServiceError):
    """Sign-in failed: ``invalid``, ``locked`` or ``inactive``."""

    code = "auth_invalid"


class OriginalChangedError(ServiceError):
    """An archived original no longer matches its stored SHA-256."""

    code = "original_changed"
