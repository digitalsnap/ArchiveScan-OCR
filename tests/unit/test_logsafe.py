"""The log says what went wrong and where, never a file name or other text of the error."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from app.logsafe import SafeFormatter, describe


def _caught(action) -> BaseException:
    try:
        action()
    except Exception as exc:
        return exc
    raise AssertionError("nothing was raised")


def test_no_file_name_in_a_log_line(tmp_path: Path) -> None:
    exc = _caught(lambda: (tmp_path / "Juan dela Cruz.png").read_bytes())
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "Could not read", None,
                               (type(exc), exc, exc.__traceback__))
    line = SafeFormatter("%(message)s").format(record)
    assert "Juan" not in line and "FileNotFoundError (2)" in line
    assert "test_logsafe.py:" in line and "Could not read" in line


def test_the_error_behind_an_error_is_named_too() -> None:
    def failing() -> None:
        try:
            sqlite3.connect(":memory:").execute("SELECT * FROM nowhere")
        except sqlite3.Error as exc:
            raise ValueError("Juan dela Cruz") from exc

    text = describe(_caught(failing))
    assert "Juan" not in text
    assert text.startswith("ValueError at") and "no such table: nowhere" in text
