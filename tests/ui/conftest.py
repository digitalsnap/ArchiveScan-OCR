"""UI test guard: a modal dialog nobody expected fails the test instead of hanging it."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox


def _fail(*args, **_kwargs):
    text = next((a for a in args if isinstance(a, str) and len(a) > 15), repr(args))
    raise AssertionError(f"unexpected modal dialog: {text}")


@pytest.fixture(autouse=True)
def no_blocking_dialogs(monkeypatch):
    """Replace blocking dialog calls; tests that expect one patch it themselves."""
    for name in ("warning", "critical", "information", "question", "about"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(_fail))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: _fail(self.text()))
    monkeypatch.setattr(QDialog, "exec", lambda self: _fail(self.windowTitle()))
