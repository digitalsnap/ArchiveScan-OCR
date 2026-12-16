"""Log lines without personal details: what went wrong and where, never the error's text."""

from __future__ import annotations

import logging
import sqlite3
import traceback
from pathlib import Path


def describe(exc: BaseException) -> str:
    """Kind of an error and the code lines it went through. The text of an error is left out:
    it can hold a file name, and scans are often named after a person. Windows' error number
    and SQLite's own words are kept, as they never hold one."""
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        detail = ""
        if isinstance(current, OSError):
            number = getattr(current, "winerror", None) or current.errno
            detail = f" ({number})" if number is not None else ""
        elif isinstance(current, sqlite3.Error):
            detail = f" ({current})"
        frames = traceback.extract_tb(current.__traceback__)
        where = " > ".join(f"{Path(f.filename).name}:{f.lineno}" for f in frames)
        parts.append(f"{type(current).__name__}{detail} at {where or '?'}")
        current = current.__cause__ or current.__context__
    return "; after ".join(parts)


class SafeFormatter(logging.Formatter):
    """Writes errors as :func:`describe` does instead of with their full text."""

    def formatException(self, ei) -> str:
        """One line for an error."""
        return describe(ei[1]) if ei[1] is not None else ""
