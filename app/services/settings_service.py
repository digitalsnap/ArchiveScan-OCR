"""Archive-wide settings stored in the database ``settings`` table."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.data.db import Database
from app.data.models import User
from app.engine.pipeline import PipelineOptions
from app.engine.preprocess import PreprocessOptions
from app.services.audit import AuditAction, write_audit
from app.services.auth_service import Permission, require
from app.services.common import iso, utcnow
from app.services.errors import ValidationError

MAX_WORKERS = 8
MAX_AI_CORES = 4
MAX_LIST_LINES = 20_000  # office word list, names to redact
MAX_LINE_CHARS = 80
LIST_FIELDS = ("office_words", "redact_terms")  # audited as counts: they hold names


def clean_lines(lines: Iterable[str]) -> list[str]:
    """Trimmed, non-empty lines, each once (the first spelling of any capitalisation)."""
    seen: set[str] = set()
    kept = []
    for line in lines:
        text = " ".join(str(line).split())
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            kept.append(text)
    return kept


@dataclass
class AppSettings:
    """Values an administrator can change in Settings."""

    languages: str = "eng+fil"
    confidence_threshold: int = 70
    workers: int = 2
    energy_saver: bool = False
    auto_rotate: bool = True
    find_paper: bool = True     # phone photos: find the page, cut away what is around it
    deskew: bool = True
    crop_borders: bool = True
    denoise: bool = True
    contrast: bool = True
    threshold: bool = True
    detect_tables: bool = True
    clean_forms: bool = True    # skip dotted fill-in lines, read headings on dark bars
    copy_pictures: bool = True
    auto_correct: bool = True   # correct unsure words after OCR, then send for approval
    ai_model: bool = True       # language model chooses when several dictionary words fit
    ai_cores: int = 0           # processor cores for the language model; 0 = automatic
    skip_blank: bool = True     # blank pages (backs of two-sided scans) are not read
    # words and names of this office (barangays, streets, officials) for automatic correction
    office_words: list[str] = field(default_factory=list)
    # names and terms blacked out in redacted copies
    redact_terms: list[str] = field(default_factory=list)

    @property
    def effective_workers(self) -> int:
        """Worker threads actually used: 1 in energy-saver mode."""
        return 1 if self.energy_saver else max(1, min(MAX_WORKERS, self.workers))

    def preprocess_options(self) -> PreprocessOptions:
        """Pre-processing toggles."""
        return PreprocessOptions(auto_rotate=self.auto_rotate, find_paper=self.find_paper,
                                 deskew=self.deskew, crop_borders=self.crop_borders,
                                 denoise=self.denoise, contrast=self.contrast,
                                 threshold=self.threshold)

    def pipeline_options(self, languages: str | None = None) -> PipelineOptions:
        """Options for the OCR pipeline, optionally with a record's own languages."""
        return PipelineOptions(languages=languages or self.languages,
                               preprocess=self.preprocess_options(),
                               confidence_threshold=float(self.confidence_threshold),
                               detect_tables=self.detect_tables,
                               detect_figures=self.copy_pictures,
                               clean_forms=self.clean_forms,
                               skip_blank=self.skip_blank)

    def validate(self) -> None:
        """Raise ValidationError for out-of-range values."""
        if not 0 <= self.confidence_threshold <= 100:
            raise ValidationError("threshold_range")
        if not 1 <= self.workers <= MAX_WORKERS:
            raise ValidationError("workers_range", maximum=MAX_WORKERS)
        if not 0 <= self.ai_cores <= MAX_AI_CORES:
            raise ValidationError("ai_cores_range", maximum=MAX_AI_CORES)
        codes = [c for c in self.languages.split("+") if c]
        if not codes or any(not c.isalpha() for c in codes):
            raise ValidationError("languages_invalid")
        for name in LIST_FIELDS:
            lines = getattr(self, name)
            if len(lines) > MAX_LIST_LINES:
                raise ValidationError("list_too_long", maximum=MAX_LIST_LINES)
            if any(len(line) > MAX_LINE_CHARS for line in lines):
                raise ValidationError("line_too_long", maximum=MAX_LINE_CHARS)


class SettingsService:
    """Load and save :class:`AppSettings`."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def load(self) -> AppSettings:
        """Stored values over defaults; unknown or malformed keys are ignored."""
        defaults = AppSettings()
        values = dataclasses.asdict(defaults)
        with self.db.read() as conn:
            for row in conn.execute("SELECT key, value FROM settings"):
                if row["key"] not in values:
                    continue
                try:
                    decoded = json.loads(row["value"])
                except ValueError:
                    continue
                if isinstance(decoded, type(values[row["key"]])):
                    values[row["key"]] = decoded
        for name in LIST_FIELDS:
            values[name] = clean_lines(v for v in values[name] if isinstance(v, str))
        return AppSettings(**values)

    def save(self, actor: User, settings: AppSettings) -> AppSettings:
        """Validate and store; audits which keys changed."""
        require(actor, Permission.MANAGE_SETTINGS)
        for name in LIST_FIELDS:
            setattr(settings, name, clean_lines(getattr(settings, name)))
        settings.validate()
        before = dataclasses.asdict(self.load())
        after = dataclasses.asdict(settings)
        changed = {k: v for k, v in after.items() if before.get(k) != v}
        if not changed:
            return settings
        now = iso(utcnow())
        with self.db.transaction() as conn:
            for key, value in changed.items():
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
                    " updated_at = excluded.updated_at", (key, json.dumps(value), now))
            # lists hold names of people and places: only their size is written (rule 6)
            details = {k: ({"count": len(v)} if k in LIST_FIELDS else v)
                       for k, v in changed.items()}
            write_audit(conn, actor, AuditAction.SETTINGS_CHANGE, "settings", None, details,
                        at=now)
        return settings
