"""Time spent checking records, and the checking report.

The review screen times how long people actually work on a record they can change or
approve: :class:`ActiveTime` adds up the time between uses of the keyboard or mouse and
leaves out pauses longer than :data:`PAUSE_SECONDS`. When the person leaves the record the
time is stored with :meth:`CheckingService.record`, without the person's name: the report
adds times up per record and per kind of document, never per person.

The report covers approved records only, since their checking is finished. Besides minutes
per page it counts the words changed between the reading and the approved text, per 100
words read, once for automatic correction and once for people. On the office's own papers
this shows how well the reading does and how much a person still has to fix.
"""

from __future__ import annotations

import datetime as dt
import difflib
import math
import re
import sqlite3
import statistics
from collections.abc import Iterable
from dataclasses import dataclass

from app.data.db import Database
from app.data.models import User
from app.services.auth_service import Permission, require
from app.services.common import Clock, iso, new_uuid, utcnow, write_outbox

PAUSE_SECONDS = 120.0       # a longer gap between two uses of keyboard or mouse is a break
MIN_SECONDS = 5.0           # shorter visits (opened by mistake, a glance) are not kept
MAX_SECONDS = 8 * 3600.0    # one sitting never counts for more than a working day
FINISHED = ("approved", "archived")
_PAGE_MARK = re.compile(r"--- Page \d+ ---")


class ActiveTime:
    """Adds up working time from the moments the keyboard or mouse is used.

    Times are monotonic seconds (``time.monotonic()``). The time between two uses counts
    only when it is no longer than ``pause``.
    """

    def __init__(self, pause: float = PAUSE_SECONDS) -> None:
        self.pause = pause
        self.seconds = 0.0
        self._last: float | None = None

    def touch(self, now: float) -> None:
        """The keyboard or mouse was used at ``now``."""
        if self._last is not None and 0.0 <= now - self._last <= self.pause:
            self.seconds += now - self._last
        self._last = now

    def stop(self) -> None:
        """A break begins (the screen locked): the next use starts a new stretch."""
        self._last = None

    def take(self) -> float:
        """The time counted so far; counting starts again from zero."""
        seconds, self.seconds, self._last = self.seconds, 0.0, None
        return seconds


def words_of(text: str) -> list[str]:
    """The words of a version's plain text, without the page markers between pages."""
    return [word for line in text.splitlines() if not _PAGE_MARK.fullmatch(line.strip())
            for word in line.split()]


def words_changed(before: str, after: str) -> int:
    """How many words of ``before`` are not kept as they were in ``after`` (changed or
    taken out). Words only added in ``after`` do not count."""
    old, new = words_of(before), words_of(after)
    if not old:
        return 0
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    return len(old) - sum(block.size for block in matcher.get_matching_blocks())


@dataclass(frozen=True)
class RecordTiming:
    """Checking time and corrections of one approved record."""

    record_id: int
    doc_type: str          # "" when not given
    pages: int             # pages read (blank and removed pages left out)
    seconds: float         # checking time of everyone who worked on it
    words_read: int
    auto_changed: int      # words automatic correction changed
    people_changed: int    # words people changed after that

    @property
    def minutes_per_page(self) -> float | None:
        """Minutes of checking per page read (None without pages)."""
        return self.seconds / 60.0 / self.pages if self.pages else None


@dataclass(frozen=True)
class Totals:
    """Sums over a group of approved records."""

    records: int = 0
    pages: int = 0
    seconds: float = 0.0
    words_read: int = 0
    auto_changed: int = 0
    people_changed: int = 0

    @classmethod
    def of(cls, timings: Iterable[RecordTiming]) -> Totals:
        """Add up the records."""
        items = list(timings)
        return cls(len(items), sum(t.pages for t in items), sum(t.seconds for t in items),
                   sum(t.words_read for t in items), sum(t.auto_changed for t in items),
                   sum(t.people_changed for t in items))

    @property
    def minutes_per_page(self) -> float | None:
        """All checking minutes over all pages (None without pages)."""
        return self.seconds / 60.0 / self.pages if self.pages else None

    @property
    def pages_per_hour(self) -> float | None:
        """Pages checked in an hour of checking (None without time)."""
        return self.pages * 3600.0 / self.seconds if self.seconds else None

    @property
    def auto_per_100(self) -> float | None:
        """Words changed by automatic correction per 100 words read."""
        return 100.0 * self.auto_changed / self.words_read if self.words_read else None

    @property
    def people_per_100(self) -> float | None:
        """Words people corrected per 100 words read."""
        return 100.0 * self.people_changed / self.words_read if self.words_read else None


@dataclass(frozen=True)
class CheckingReport:
    """What the checking report shows."""

    total: Totals
    by_type: list[tuple[str, Totals]]       # kind of document ("" none given), most pages first
    median_minutes_per_page: float | None   # the middle record, so one long day does not skew
    in_progress: int                        # records with checking time, not yet approved
    since: str | None                       # approved on or after (UTC ISO); None: all

    @classmethod
    def build(cls, timings: list[RecordTiming], in_progress: int,
              since: str | None) -> CheckingReport:
        """Group the records and work out the figures."""
        groups: dict[str, list[RecordTiming]] = {}
        for timing in timings:
            groups.setdefault(timing.doc_type, []).append(timing)
        by_type = sorted(((name, Totals.of(items)) for name, items in groups.items()),
                         key=lambda item: (-item[1].pages, item[0].casefold()))
        per_page = [m for t in timings if (m := t.minutes_per_page) is not None]
        median = statistics.median(per_page) if per_page else None
        return cls(Totals.of(timings), by_type, median, in_progress, since)


class CheckingService:
    """Store checking time and report it."""

    def __init__(self, db: Database, clock: Clock = utcnow) -> None:
        self.db = db
        self.clock = clock

    def record(self, user: User, record_id: int, seconds: float,
               started_at: dt.datetime) -> bool:
        """Keep ``seconds`` of checking on a record. Returns False when it was too short to
        keep or the record is gone. The person's role is kept, not who they are."""
        require(user, Permission.EDIT)
        if not math.isfinite(seconds) or seconds < MIN_SECONDS:
            return False
        seconds = round(min(seconds, MAX_SECONDS), 1)
        stamp = iso(self.clock())
        with self.db.transaction() as conn:
            row = conn.execute("SELECT uuid FROM records WHERE id = ? AND deleted_at IS NULL",
                               (record_id,)).fetchone()
            if row is None:
                return False
            uid = new_uuid()
            role = str(user.role)
            conn.execute(
                "INSERT INTO checking_sessions (uuid, record_id, role, seconds, started_at,"
                " ended_at) VALUES (?, ?, ?, ?, ?, ?)",
                (uid, record_id, role, seconds, iso(started_at), stamp))
            write_outbox(conn, "checking_session", uid, 1, "insert",
                         {"record_uuid": row["uuid"], "role": role, "seconds": seconds,
                          "started_at": iso(started_at), "ended_at": stamp}, stamp)
        return True

    def report(self, user: User, days: int | None = None) -> CheckingReport:
        """Checking time and corrections of the records approved in the last ``days`` days
        (all approved records when None)."""
        require(user, Permission.VIEW_AUDIT)
        since = iso(self.clock() - dt.timedelta(days=days)) if days else None
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT r.id, r.doc_type, SUM(c.seconds) AS seconds FROM records r"
                " JOIN checking_sessions c ON c.record_id = r.id"
                " WHERE r.deleted_at IS NULL AND r.status IN (?, ?)"
                " AND (? IS NULL OR r.approved_at >= ?)"
                " GROUP BY r.id ORDER BY r.approved_at, r.id",
                (*FINISHED, since, since)).fetchall()
            in_progress = conn.execute(
                "SELECT COUNT(DISTINCT c.record_id) FROM checking_sessions c"
                " JOIN records r ON r.id = c.record_id"
                " WHERE r.deleted_at IS NULL AND r.status NOT IN (?, ?)", FINISHED).fetchone()[0]
            timings = [_timing(conn, row) for row in rows]
        return CheckingReport.build(timings, int(in_progress), since)


def _latest_text(conn: sqlite3.Connection, record_id: int, sources: tuple[str, ...]) -> str:
    """Plain text of the record's newest version from one of ``sources`` ("" none)."""
    marks = ", ".join("?" * len(sources))
    row = conn.execute(f"SELECT plain_text FROM versions WHERE record_id = ? AND source IN"
                       f" ({marks}) ORDER BY version_no DESC LIMIT 1",
                       (record_id, *sources)).fetchone()
    return row[0] if row else ""


def _timing(conn: sqlite3.Connection, row: sqlite3.Row) -> RecordTiming:
    record_id = int(row["id"])
    pages = conn.execute("SELECT COUNT(*) FROM pages WHERE record_id = ? AND removed_at IS NULL"
                         " AND NOT (blank = 1 AND read_anyway = 0)", (record_id,)).fetchone()[0]
    read = _latest_text(conn, record_id, ("ocr",))
    machine = _latest_text(conn, record_id, ("ocr", "ai"))  # the reading, corrected or not
    final = _latest_text(conn, record_id, ("ocr", "ai", "edit"))
    return RecordTiming(record_id, (row["doc_type"] or "").strip(), int(pages),
                        float(row["seconds"]), len(words_of(read)),
                        words_changed(read, machine), words_changed(machine, final))
