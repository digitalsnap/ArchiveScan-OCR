"""SQLite access: connections (WAL, foreign keys, busy timeout), transactions, migrations."""

from __future__ import annotations

import contextlib
import datetime as dt
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from app import config

MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


class MigrationError(RuntimeError):
    """A migration file failed to apply."""


class Database:
    """Opens short-lived connections to the archive database.

    Every thread (UI, each OCR worker) opens its own connection; SQLite in WAL mode lets
    readers run alongside the single writer, and ``busy_timeout`` waits out brief locks.
    """

    def __init__(self, path: Path, migrations: Path | None = None) -> None:
        self.path = Path(path)
        self.migrations = migrations or config.migrations_dir()

    def connect(self) -> sqlite3.Connection:
        """New connection in autocommit mode with the app's pragmas applied."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")  # survive power cuts, not just app crashes
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=15000")
        return conn

    @contextlib.contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Connection for reads; closed afterwards."""
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """``BEGIN IMMEDIATE`` ... ``COMMIT``; rolls back on any exception."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    def schema_version(self) -> int:
        """Highest applied migration number (0 for a new database)."""
        with self.read() as conn:
            self._ensure_version_table(conn)
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            return int(row[0] or 0)

    @staticmethod
    def _ensure_version_table(conn: sqlite3.Connection) -> None:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            " version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)")

    def pending_migrations(self) -> list[tuple[int, Path]]:
        """Migration files newer than the current schema version, in order."""
        current = self.schema_version()
        found: list[tuple[int, Path]] = []
        for path in sorted(self.migrations.glob("*.sql")):
            match = MIGRATION_NAME.match(path.name)
            if match and int(match.group(1)) > current:
                found.append((int(match.group(1)), path))
        return found

    def migrate(self) -> int:
        """Apply pending migrations, each in its own transaction. Returns the new version."""
        for number, path in self.pending_migrations():
            sql = path.read_text(encoding="utf-8")
            now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
            conn = self.connect()
            try:
                self._ensure_version_table(conn)
                conn.executescript(
                    f"BEGIN IMMEDIATE;\n{sql}\n;"
                    f"INSERT INTO schema_version (version, name, applied_at) "
                    f"VALUES ({number}, '{path.name}', '{now}');\nCOMMIT;")
            except sqlite3.Error as exc:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise MigrationError(f"{path.name}: {exc}") from exc
            finally:
                conn.close()
        return self.schema_version()

    def integrity_ok(self) -> bool:
        """``PRAGMA integrity_check`` returns 'ok'."""
        with self.read() as conn:
            return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    def journal_mode(self) -> str:
        """Current journal mode (expected: 'wal')."""
        with self.read() as conn:
            return str(conn.execute("PRAGMA journal_mode").fetchone()[0])
