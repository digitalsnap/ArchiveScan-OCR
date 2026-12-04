"""Small helpers shared by the services: clock, ids and the sync outbox."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import uuid
from collections.abc import Callable
from typing import Any, Literal

Clock = Callable[[], dt.datetime]
Operation = Literal["insert", "update", "delete"]


def utcnow() -> dt.datetime:
    """Current UTC time (timezone-aware)."""
    return dt.datetime.now(dt.UTC)


def iso(moment: dt.datetime) -> str:
    """UTC ISO-8601 string with seconds precision."""
    return moment.astimezone(dt.UTC).isoformat(timespec="seconds")


def queue_stamp(moment: dt.datetime) -> str:
    """UTC ISO-8601 with microseconds: the first-in-first-out key of the queues.

    Sorts correctly against older seconds-only values ("...:00+00:00" < "...:00.5+00:00").
    """
    return moment.astimezone(dt.UTC).isoformat(timespec="microseconds")


def parse_iso(value: str) -> dt.datetime:
    """Inverse of :func:`iso`."""
    return dt.datetime.fromisoformat(value)


def new_uuid() -> str:
    """Random UUID4 string."""
    return str(uuid.uuid4())


def write_outbox(conn: sqlite3.Connection, entity_type: str, entity_uuid: str,
                 entity_version: int, operation: Operation, payload: dict[str, Any],
                 at: str) -> None:
    """Queue a change for a future sync service (same transaction as the change itself)."""
    conn.execute(
        "INSERT INTO outbox (entity_type, entity_uuid, entity_version, operation, payload,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (entity_type, entity_uuid, entity_version, operation,
         json.dumps(payload, ensure_ascii=False), at))
