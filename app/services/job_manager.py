"""Background OCR queue on a QThreadPool so the window never freezes.

Workers call :class:`app.services.processing.ProcessingService` (each opens its own SQLite
connections). Progress is reported through Qt signals, which Qt delivers on the GUI thread.
"""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.data.models import RecordStatus
from app.services.processing import ProcessingService

log = logging.getLogger(__name__)


class _Signals(QObject):
    started = Signal(int)
    progress = Signal(int, int, int)
    finished = Signal(int, str)


class _Job(QRunnable):
    def __init__(self, service: ProcessingService, record_id: int, signals: _Signals,
                 cancel: threading.Event) -> None:
        super().__init__()
        self.service = service
        self.record_id = record_id
        self.signals = signals
        self.cancel = cancel
        self.setAutoDelete(True)

    def run(self) -> None:
        self.signals.started.emit(self.record_id)
        try:
            status = self.service.process_record(
                self.record_id, cancel=self.cancel,
                progress=lambda done, total: self.signals.progress.emit(self.record_id, done,
                                                                        total))
        except Exception:  # never let a worker thread die silently
            log.exception("Unexpected error in OCR worker")
            status = RecordStatus.FAILED
        self.signals.finished.emit(self.record_id, str(status))


class JobManager(QObject):
    """Queue of records to OCR, processed by ``workers`` threads."""

    job_started = Signal(int)
    job_progress = Signal(int, int, int)  # record id, pages done, pages total
    job_finished = Signal(int, str)       # record id, resulting status
    queue_changed = Signal()

    def __init__(self, processing: ProcessingService, workers: int = 2,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.processing = processing
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, workers))
        self._signals = _Signals()
        self._signals.started.connect(self.job_started)
        self._signals.progress.connect(self.job_progress)
        self._signals.finished.connect(self._on_finished)
        self._active: set[int] = set()
        self._cancel = threading.Event()

    @property
    def workers(self) -> int:
        """Current number of worker threads."""
        return self.pool.maxThreadCount()

    def set_workers(self, count: int) -> None:
        """Change the worker count (energy-saver mode uses 1)."""
        self.pool.setMaxThreadCount(max(1, count))

    def active_ids(self) -> set[int]:
        """Records queued or running."""
        return set(self._active)

    def is_busy(self) -> bool:
        """True while any record is queued or running."""
        return bool(self._active)

    def enqueue(self, record_ids: list[int]) -> int:
        """Queue records (duplicates ignored). Returns how many were added."""
        added = 0
        self._cancel.clear()
        for record_id in record_ids:
            if record_id in self._active:
                continue
            self._active.add(record_id)
            self.pool.start(_Job(self.processing, record_id, self._signals, self._cancel))
            added += 1
        if added:
            self.queue_changed.emit()
        return added

    def enqueue_pending(self) -> int:
        """Queue every record waiting for OCR."""
        return self.enqueue(self.processing.pending_ids())

    def resume_interrupted(self) -> list[int]:
        """After a crash: re-queue records left in ``processing`` plus anything pending."""
        recovered = self.processing.recover_interrupted()
        self.enqueue_pending()
        return recovered

    def _on_finished(self, record_id: int, status: str) -> None:
        self._active.discard(record_id)
        self.job_finished.emit(record_id, status)
        self.queue_changed.emit()

    def shutdown(self, wait_ms: int = 30000) -> bool:
        """Stop between pages and wait for workers. Unfinished records resume next start."""
        self._cancel.set()
        self.pool.clear()
        return self.pool.waitForDone(wait_ms)

    def wait(self, wait_ms: int = 600000) -> bool:
        """Block until the queue is empty (tests and shutdown)."""
        return self.pool.waitForDone(wait_ms)
