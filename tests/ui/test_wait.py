"""The wait window runs slow work in the background and hands back its result or error."""

from __future__ import annotations

import threading

import pytest

from app.ui.common import run_with_wait

pytestmark = pytest.mark.ui


def test_wait_window_returns_the_result_from_another_thread(qtbot) -> None:
    gui_thread = threading.get_ident()
    worker_thread = run_with_wait(None, "Export", "Working", threading.get_ident)
    assert worker_thread != gui_thread


def test_wait_window_raises_the_error_in_the_gui_thread(qtbot) -> None:
    def fail() -> None:
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        run_with_wait(None, "Export", "Working", fail)
