"""The wait window runs slow work in the background and hands back its result or error."""

from __future__ import annotations

import threading
import time

import pytest
from PySide6.QtCore import QTimer

from app.ui import common
from app.ui.common import run_with_wait

pytestmark = pytest.mark.ui


def test_wait_window_returns_the_result_from_another_thread(qtbot) -> None:
    gui_thread = threading.get_ident()
    worker_thread = run_with_wait(None, "Export", "Working", threading.get_ident)
    assert worker_thread != gui_thread


def test_small_work_shows_no_wait_window(qtbot, monkeypatch) -> None:
    shown: list[str] = []
    monkeypatch.setattr(common.WaitDialog, "show", lambda _self: shown.append("shown"))
    assert run_with_wait(None, "Import", "Working", lambda: 7, quick_s=5) == 7
    assert not shown
    assert run_with_wait(None, "Import", "Working", lambda: time.sleep(0.2) or 8,
                         quick_s=0.01) == 8
    assert shown == ["shown"]


def test_the_window_goes_on_painting_while_small_work_runs(qtbot) -> None:
    ticks: list[int] = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(10)
    run_with_wait(None, "Import", "Working", lambda: time.sleep(0.2), quick_s=5)
    timer.stop()
    assert len(ticks) > 3


def test_wait_window_raises_the_error_in_the_gui_thread(qtbot) -> None:
    def fail() -> None:
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        run_with_wait(None, "Export", "Working", fail)
