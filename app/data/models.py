"""Typed rows for the archive database."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.engine.document import EditableDocument
from app.engine.ocr.base import OcrWord


class RecordStatus(StrEnum):
    """Lifecycle of a record."""

    IMPORTED = "imported"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    RETURNED = "returned"
    APPROVED = "approved"
    ARCHIVED = "archived"
    FAILED = "failed"


class AiState(StrEnum):
    """Automatic correction stage of a record (after OCR, before approval)."""

    NONE = "none"
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    SKIPPED = "skipped"
    FAILED = "failed"


EDITABLE_STATUSES = frozenset({RecordStatus.NEEDS_REVIEW, RecordStatus.RETURNED})
FINAL_STATUSES = frozenset({RecordStatus.APPROVED, RecordStatus.ARCHIVED})
HAS_TEXT_STATUSES = EDITABLE_STATUSES | FINAL_STATUSES


class Role(StrEnum):
    """Local account roles."""

    ENCODER = "encoder"
    REVIEWER = "reviewer"
    ADMIN = "admin"


def split_tags(raw: str) -> list[str]:
    """'a, b,,c' -> ['a', 'b', 'c']."""
    return [t.strip() for t in raw.split(",") if t.strip()]


def join_tags(tags: list[str]) -> str:
    """['a', 'b'] -> 'a, b' (commas inside a tag become spaces)."""
    return ", ".join(t.replace(",", " ").strip() for t in tags if t.strip())


@dataclass
class User:
    """A local account (password hash never leaves the auth service)."""

    id: int
    uuid: str
    version: int
    username: str
    full_name: str
    role: Role
    active: bool
    failed_attempts: int
    locked_until: str | None
    must_change_password: bool
    created_at: str
    last_login_at: str | None

    @property
    def display_name(self) -> str:
        """Full name, or the username when no name is set."""
        return self.full_name or self.username

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> User:
        """Build from a ``users`` row."""
        return cls(id=row["id"], uuid=row["uuid"], version=row["version"],
                   username=row["username"], full_name=row["full_name"], role=Role(row["role"]),
                   active=bool(row["active"]), failed_attempts=row["failed_attempts"],
                   locked_until=row["locked_until"],
                   must_change_password=bool(row["must_change_password"]),
                   created_at=row["created_at"], last_login_at=row["last_login_at"])


@dataclass
class Record:
    """A scanned record (one or more pages) and its review state."""

    id: int
    uuid: str
    version: int
    ref_no: str
    title: str
    doc_type: str
    office: str
    doc_date: str | None
    tags: list[str]
    language: str
    status: RecordStatus
    status_note: str | None
    error: str | None
    attempts: int
    record_dir: str
    created_by: int | None
    submitted_at: str | None
    submitted_by: int | None
    approved_at: str | None
    approved_by: int | None
    created_at: str
    updated_at: str
    deleted_at: str | None = None
    page_count: int = 0
    queued_at: str | None = None
    ai_state: AiState = AiState.NONE
    ai_note: str | None = None

    @property
    def correcting(self) -> bool:
        """True while automatic correction is waiting for or working on this record."""
        return self.ai_state in (AiState.QUEUED, AiState.RUNNING)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Record:
        """Build from a ``records`` row (optionally with a ``page_count`` column)."""
        keys = row.keys()
        return cls(id=row["id"], uuid=row["uuid"], version=row["version"], ref_no=row["ref_no"],
                   title=row["title"], doc_type=row["doc_type"], office=row["office"],
                   doc_date=row["doc_date"], tags=split_tags(row["tags"]),
                   language=row["language"], status=RecordStatus(row["status"]),
                   status_note=row["status_note"], error=row["error"],
                   attempts=row["attempts"], record_dir=row["record_dir"],
                   created_by=row["created_by"], submitted_at=row["submitted_at"],
                   submitted_by=row["submitted_by"], approved_at=row["approved_at"],
                   approved_by=row["approved_by"], created_at=row["created_at"],
                   updated_at=row["updated_at"], deleted_at=row["deleted_at"],
                   page_count=row["page_count"] if "page_count" in keys else 0,
                   queued_at=row["queued_at"] if "queued_at" in keys else None,
                   ai_state=AiState(row["ai_state"]) if "ai_state" in keys else AiState.NONE,
                   ai_note=row["ai_note"] if "ai_note" in keys else None)

    def to_payload(self) -> dict[str, Any]:
        """Metadata snapshot for the outbox (no document text)."""
        return {"uuid": self.uuid, "version": self.version, "ref_no": self.ref_no,
                "title": self.title, "doc_type": self.doc_type, "office": self.office,
                "doc_date": self.doc_date, "tags": self.tags, "language": self.language,
                "status": str(self.status), "updated_at": self.updated_at}


@dataclass
class Page:
    """One page of a record and where its original lives."""

    id: int
    uuid: str
    version: int
    record_id: int
    page_no: int
    source_file: str
    source_name: str
    source_sha256: str
    source_page_index: int
    display_path: str | None
    width: int | None
    height: int | None
    dpi: int | None
    low_dpi: bool
    user_rotation: int | None = None  # clockwise degrees set by a person; None: automatic
    part: str = ""                    # "left"/"right": one half of a two-page spread
    blank: bool = False               # found blank and not read
    read_anyway: bool = False         # a person asked for it to be read even if blank
    removed_at: str | None = None     # taken out of the record by a person
    needs_read: bool = False          # changed since it was read: read it (only it) again

    @property
    def changed(self) -> bool:
        """Turned or split by a person: the original page is not used as it is."""
        return self.user_rotation is not None or bool(self.part)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Page:
        """Build from a ``pages`` row."""
        return cls(id=row["id"], uuid=row["uuid"], version=row["version"],
                   record_id=row["record_id"], page_no=row["page_no"],
                   source_file=row["source_file"], source_name=row["source_name"],
                   source_sha256=row["source_sha256"],
                   source_page_index=row["source_page_index"],
                   display_path=row["display_path"], width=row["width"], height=row["height"],
                   dpi=row["dpi"], low_dpi=bool(row["low_dpi"]),
                   user_rotation=row["user_rotation"], part=row["part"],
                   blank=bool(row["blank"]), read_anyway=bool(row["read_anyway"]),
                   removed_at=row["removed_at"], needs_read=bool(row["needs_read"]))


@dataclass
class OcrResultRow:
    """Stored OCR output for a page."""

    id: int
    page_id: int
    engine: str
    languages: str
    words: list[OcrWord]
    mean_conf: float
    weak_words: int
    rotation: int
    skew: float
    steps: list[str]
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> OcrResultRow:
        """Build from an ``ocr_results`` row."""
        words = [OcrWord.from_dict(w) for w in json.loads(row["words_json"])]
        return cls(id=row["id"], page_id=row["page_id"], engine=row["engine"],
                   languages=row["languages"], words=words, mean_conf=row["mean_conf"],
                   weak_words=row["weak_words"], rotation=row["rotation"], skew=row["skew"],
                   steps=[s for s in row["steps"].split(",") if s],
                   created_at=row["created_at"])


@dataclass
class VersionRow:
    """A saved version of a record's text."""

    id: int
    uuid: str
    record_id: int
    version_no: int
    source: str
    content: EditableDocument
    plain_text: str
    created_by: int | None
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> VersionRow:
        """Build from a ``versions`` row."""
        return cls(id=row["id"], uuid=row["uuid"], record_id=row["record_id"],
                   version_no=row["version_no"], source=row["source"],
                   content=EditableDocument.from_json(row["content_json"]),
                   plain_text=row["plain_text"], created_by=row["created_by"],
                   created_at=row["created_at"])


@dataclass
class AuditEntry:
    """One append-only audit log line."""

    id: int
    at: str
    username: str | None
    action: str
    entity_type: str | None
    entity_uuid: str | None
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> AuditEntry:
        """Build from an ``audit_log`` row."""
        return cls(id=row["id"], at=row["at"], username=row["username"], action=row["action"],
                   entity_type=row["entity_type"], entity_uuid=row["entity_uuid"],
                   details=json.loads(row["details"] or "{}"))


@dataclass
class SearchHit:
    """A full-text search result."""

    record: Record
    snippet: str
    rank: float
