"""The subscription rules: a 30-day trial, licences per PC, renewal and read-only mode.

Everything is decided on this PC, with no internet:

- **Trial.** The first 30 days from the first start need no licence.
- **Licence.** A signed licence file (:mod:`app.licensing.licence`) that names this PC's
  machine code covers it from its first to its last day.
- **Grace.** For 14 days after the last day everything still works, with a warning, so an
  office whose renewal is still going through purchasing is not stopped.
- **Read-only.** After that, or after the trial, records can still be opened, checked,
  approved, searched and exported, but no new scans are imported or read. Nobody is ever
  locked out of the records they already have.

A PC clock set back does not bring a trial or licence back: the latest date seen is kept
in the archive and in the user's ArchiveScan folder, and the later of that and today counts.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app import config
from app.data.db import Database
from app.data.models import User
from app.fsutil import atomic_write_text
from app.licensing.keys import trusted_keys
from app.licensing.licence import MAX_FILE_BYTES, Licence, LicenceFileError, read_licence
from app.licensing.machine import machine_code
from app.services.audit import AuditAction, write_audit
from app.services.auth_service import Permission, require
from app.services.common import Clock, iso, utcnow, write_outbox
from app.services.errors import ServiceError, ValidationError

log = logging.getLogger(__name__)

TRIAL_DAYS = 30
GRACE_DAYS = 14
RENEW_WARNING_DAYS = 30
CLOCK_SLACK_DAYS = 2      # a PC this many days behind the latest date seen is "behind"
CACHE_SECONDS = 30.0
STATE_FILE = "licence-state.json"
KEY_TRIAL = "licence_trial_started"
KEY_SEEN = "licence_last_seen"


class LicenceState(StrEnum):
    """Where this PC stands."""

    TRIAL = "trial"
    TRIAL_ENDED = "trial_ended"
    ACTIVE = "active"
    GRACE = "grace"        # past the last day, inside the grace days
    EXPIRED = "expired"


@dataclass(frozen=True)
class LicenceStatus:
    """The licence situation of this PC on ``today``."""

    state: LicenceState
    today: dt.date              # the date that counts (never before the latest date seen)
    days_left: int              # days of trial, licence or grace left, today included
    machine_code: str
    licence: Licence | None = None   # the licence that applies (active, grace, expired)
    trial_ends: dt.date | None = None
    clock_behind: bool = False  # the PC's date is earlier than a date already seen
    other_pc: bool = False      # licences are installed, but none names this PC
    covered_until: dt.date | None = None  # last day, with renewals that follow on directly
    starts_later: dt.date | None = None   # first day of an installed licence still to start

    @property
    def allows_new_work(self) -> bool:
        """True while new scans may be imported and read."""
        return self.state in (LicenceState.TRIAL, LicenceState.ACTIVE, LicenceState.GRACE)

    @property
    def renewal_due(self) -> bool:
        """True from 30 days before the last day of the licence until it is renewed."""
        if self.state == LicenceState.ACTIVE:
            return self.days_left <= RENEW_WARNING_DAYS
        return self.state in (LicenceState.GRACE, LicenceState.EXPIRED)

    @property
    def grace_ends(self) -> dt.date | None:
        """Last day of the grace days of the licence that applies."""
        return self.licence.ends + dt.timedelta(days=GRACE_DAYS) if self.licence else None


class LicenceError(ServiceError):
    """New scans cannot be imported or read: ``trial_ended`` or ``licence_ended``."""

    code = "licence_ended"


def _date(value: object) -> dt.date | None:
    if not isinstance(value, str):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


class LicenceService:
    """Trial, installed licences and the read-only rule for one archive on this PC."""

    def __init__(self, db: Database, clock: Clock = utcnow,
                 machine: Callable[[], str] = machine_code,
                 trusted: Mapping[int, bytes] | None = None,
                 state_file: Path | None = None) -> None:
        self.db = db
        self.clock = clock
        self._machine = machine
        self._trusted = dict(trusted_keys() if trusted is None else trusted)
        self._state_file = state_file
        self._lock = threading.Lock()
        self._cached: tuple[float, LicenceStatus] | None = None
        self._code: str | None = None

    # ----------------------------------------------------------------- questions
    def machine_code(self) -> str:
        """This PC's machine code (read once)."""
        if self._code is None:
            self._code = self._machine()
        return self._code

    def status(self, fresh: bool = False) -> LicenceStatus:
        """This PC's licence situation now (remembered for 30 seconds)."""
        with self._lock:
            now = time.monotonic()
            if not fresh and self._cached and now - self._cached[0] < CACHE_SECONDS:
                return self._cached[1]
            status = self._evaluate()
            self._cached = (now, status)
            return status

    def allows_new_work(self) -> bool:
        """True while new scans may be imported and read."""
        return self.status().allows_new_work

    def check_new_work(self) -> None:
        """Raise :class:`LicenceError` when new scans may not be imported or read."""
        status = self.status()
        if not status.allows_new_work:
            code = "trial_ended" if status.state == LicenceState.TRIAL_ENDED else "licence_ended"
            raise LicenceError(code)

    def installed(self) -> list[Licence]:
        """Installed licences whose signatures check out, newest last day first."""
        with self.db.read() as conn:
            rows = conn.execute("SELECT content FROM licences ORDER BY ends_on DESC, id DESC")
            texts = [str(r[0]) for r in rows]
        licences = []
        for text in texts:
            try:
                licences.append(read_licence(text, self._trusted))
            except LicenceFileError as exc:
                log.warning("An installed licence was not accepted (%s)", exc.code)
        return licences

    # ----------------------------------------------------------------- installing
    def install_text(self, actor: User, text: str) -> Licence:
        """Check and install a licence file's text. Installing the same licence twice is
        harmless. Raises ValidationError with the reason when it is not accepted."""
        require(actor, Permission.MANAGE_SETTINGS)
        try:
            licence = read_licence(text, self._trusted)
        except LicenceFileError as exc:
            raise ValidationError(exc.code) from exc
        if not licence.covers(self.machine_code()):
            raise ValidationError("licence_other_pc", machine=self.machine_code())
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            if conn.execute("SELECT 1 FROM licences WHERE uuid = ?",
                            (licence.licence_id,)).fetchone():
                return licence
            conn.execute("INSERT INTO licences (uuid, content, ends_on, installed_by,"
                         " installed_at) VALUES (?, ?, ?, ?, ?)",
                         (licence.licence_id, text, licence.ends.isoformat(), actor.id, stamp))
            write_audit(conn, actor, AuditAction.LICENCE_INSTALL, "licence",
                        licence.licence_id, licence.audit_details(), at=stamp)
            write_outbox(conn, "licence", licence.licence_id, 1, "insert",
                         licence.audit_details(), stamp)
        with self._lock:
            self._cached = None
        log.info("Licence installed (%s, ends %s)", licence.plan, licence.ends.isoformat())
        return licence

    def install_file(self, actor: User, path: Path) -> Licence:
        """Install the licence file at ``path`` (see :meth:`install_text`)."""
        require(actor, Permission.MANAGE_SETTINGS)
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise ValidationError("licence_damaged")
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValidationError("licence_unreadable", name=path.name) from exc
        return self.install_text(actor, text)

    # ----------------------------------------------------------------- the rules
    def _evaluate(self) -> LicenceStatus:
        real_today = self.clock().astimezone().date()
        trial_started, last_seen = self._remembered()
        today = max(real_today, last_seen) if last_seen else real_today
        behind = last_seen is not None and (last_seen - real_today).days > CLOCK_SLACK_DAYS
        if trial_started is None or trial_started > today:
            trial_started = today
        self._remember(trial_started, today)

        code = self.machine_code()
        licences = self.installed()
        mine = [lic for lic in licences if lic.covers(code) and lic.starts <= today]
        later = sorted((lic for lic in licences if lic.covers(code) and lic.starts > today),
                       key=lambda lic: lic.starts)
        base = {"today": today, "machine_code": code, "clock_behind": behind,
                "starts_later": later[0].starts if later else None}
        if mine:
            best = max(mine, key=lambda lic: lic.ends)
            grace_end = best.ends + dt.timedelta(days=GRACE_DAYS)
            if today <= best.ends:
                until = best.ends
                for lic in later:  # renewed early: the next licence goes on where this ends
                    if lic.starts <= until + dt.timedelta(days=1):
                        until = max(until, lic.ends)
                base["covered_until"] = until
                state, left = LicenceState.ACTIVE, (until - today).days + 1
            elif today <= grace_end:
                state, left = LicenceState.GRACE, (grace_end - today).days + 1
            else:
                state, left = LicenceState.EXPIRED, 0
            return LicenceStatus(state=state, days_left=left, licence=best, **base)
        trial_ends = trial_started + dt.timedelta(days=TRIAL_DAYS - 1)
        other_pc = any(not lic.covers(code) for lic in licences)
        if today <= trial_ends:
            return LicenceStatus(state=LicenceState.TRIAL, days_left=(trial_ends - today).days + 1,
                                 trial_ends=trial_ends, other_pc=other_pc, **base)
        return LicenceStatus(state=LicenceState.TRIAL_ENDED, days_left=0, trial_ends=trial_ends,
                             other_pc=other_pc, **base)

    # ----------------------------------------------------------------- remembered dates
    def _file(self) -> Path:
        return self._state_file or config.user_data_dir() / STATE_FILE

    def _remembered(self) -> tuple[dt.date | None, dt.date | None]:
        """Trial start and latest date seen: the earliest start and the latest date found in
        the archive and in the user's ArchiveScan folder."""
        starts: list[dt.date] = []
        seen: list[dt.date] = []
        with self.db.read() as conn:
            for row in conn.execute("SELECT key, value FROM settings WHERE key IN (?, ?)",
                                    (KEY_TRIAL, KEY_SEEN)):
                try:
                    value = _date(json.loads(row["value"]))
                except ValueError:
                    value = None
                if value:
                    (starts if row["key"] == KEY_TRIAL else seen).append(value)
        try:
            data = json.loads(self._file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict):
            for key, bucket in ((KEY_TRIAL, starts), (KEY_SEEN, seen)):
                value = _date(data.get(key))
                if value:
                    bucket.append(value)
        return (min(starts) if starts else None, max(seen) if seen else None)

    def _remember(self, trial_started: dt.date, today: dt.date) -> None:
        """Write both dates where they are missing or older (at most once a day)."""
        values = {KEY_TRIAL: trial_started.isoformat(), KEY_SEEN: today.isoformat()}
        with self.db.read() as conn:
            stored = {r["key"]: r["value"] for r in conn.execute(
                "SELECT key, value FROM settings WHERE key IN (?, ?)", (KEY_TRIAL, KEY_SEEN))}
        changed = {k: json.dumps(v) for k, v in values.items() if stored.get(k) != json.dumps(v)}
        if changed:
            stamp = iso(self.clock())
            with self.db.transaction() as conn:
                for key, value in changed.items():
                    conn.execute(
                        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
                        " ON CONFLICT(key) DO UPDATE SET value = excluded.value,"
                        " updated_at = excluded.updated_at", (key, value, stamp))
        path = self._file()
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = None
        if current != values:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_text(path, json.dumps(values, indent=2))
            except OSError:
                log.warning("The licence dates could not be saved in the user folder")
