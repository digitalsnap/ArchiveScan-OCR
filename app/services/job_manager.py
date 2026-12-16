"""Background queues so the window never freezes.

* OCR: a QThreadPool of ``workers`` threads calling
  :class:`app.services.processing.ProcessingService`. Jobs start in queue order and the pool
  runs equal-priority jobs first in, first out.
* Automatic correction: one thread that takes the record that has waited longest, corrects
  it (:class:`app.services.correction.CorrectionService`) and is the only owner of the
  language-model helper (:class:`app.services.correction.ModelGate`).

The two stages never wait on each other: OCR puts a record in the correction line and
moves on; the correction thread looks for work when woken and every few seconds. Each
worker opens its own SQLite connections. Progress is reported through Qt signals, which Qt
delivers on the GUI thread.
"""

from __future__ import annotations

import contextlib
import logging
import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.data.models import AiState, RecordStatus
from app.services.correction import CorrectionService, ModelGate
from app.services.processing import ProcessingService

log = logging.getLogger(__name__)
CORRECTION_POLL_S = 3.0


class _Signals(QObject):
    started = Signal(int)
    progress = Signal(int, int, int)
    finished = Signal(int, str)
    correction_started = Signal(int)
    correction_finished = Signal(int, str)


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


class _CorrectionThread(threading.Thread):
    """Takes queued records one at a time, oldest first, until stopped."""

    def __init__(self, service: CorrectionService, gate: ModelGate, signals: _Signals,
                 wake: threading.Event, stop: threading.Event,
                 poll_s: float = CORRECTION_POLL_S) -> None:
        super().__init__(name="correction", daemon=True)
        self.service = service
        self.gate = gate
        self.signals = signals
        self.wake = wake
        self.stop = stop
        self.poll_s = poll_s
        self.current: int | None = None

    def run(self) -> None:
        try:
            while not self.stop.is_set():
                try:
                    if not self._one():
                        self.gate.close_if_idle()
                        self.service.forget_if_idle()
                        self.wake.wait(self.poll_s)
                        self.wake.clear()
                except Exception:  # keep the line moving; the record itself is handled
                    log.exception("Unexpected error in the correction thread")
                    self.stop.wait(self.poll_s)
        finally:
            self.gate.close()

    def _one(self) -> bool:
        record = self.service.claim_next()
        if record is None:
            return False
        self.current = record.id
        self.signals.correction_started.emit(record.id)
        state = AiState.RUNNING
        try:
            chooser, note = self.gate.chooser()
            state = self.service.run(record, chooser, note, cancel=self.stop)
            after = self.service.documents.get_record(record.id, include_deleted=True)
            self.gate.after_record(after.ai_note)
        except Exception:
            # e.g. the archive was busy on another PC: count it as a failed attempt (back of
            # the line, at most twice) so the record is not left "running" until a restart
            with contextlib.suppress(Exception):
                state = self.service.attempt_failed(record, "unexpected")
            raise
        finally:
            self.current = None
            self.signals.correction_finished.emit(record.id, str(state))
        return True


class JobManager(QObject):
    """OCR queue processed by ``workers`` threads, then the correction line."""

    job_started = Signal(int)
    job_progress = Signal(int, int, int)  # record id, pages done, pages total
    job_finished = Signal(int, str)       # record id, resulting status
    correction_started = Signal(int)
    correction_finished = Signal(int, str)  # record id, ai_state
    queue_changed = Signal()

    def __init__(self, processing: ProcessingService, workers: int = 2,
                 correction: CorrectionService | None = None, gate: ModelGate | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.processing = processing
        self.correction = correction
        self.gate = gate or ModelGate(processing.settings)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, workers))
        self._signals = _Signals()
        self._signals.started.connect(self.job_started)
        self._signals.progress.connect(self.job_progress)
        self._signals.finished.connect(self._on_finished)
        self._signals.correction_started.connect(self._on_correction_started)
        self._signals.correction_finished.connect(self._on_correction_finished)
        self._active: set[int] = set()
        self._cancel = threading.Event()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: _CorrectionThread | None = None

    @property
    def workers(self) -> int:
        """Current number of OCR worker threads."""
        return self.pool.maxThreadCount()

    def set_workers(self, count: int) -> None:
        """Change the worker count (energy-saver mode uses 1)."""
        self.pool.setMaxThreadCount(max(1, count))

    def active_ids(self) -> set[int]:
        """Records queued or running for OCR."""
        return set(self._active)

    def correcting_id(self) -> int | None:
        """Record being corrected right now."""
        return self._thread.current if self._thread is not None else None

    def correction_count(self) -> int:
        """Records waiting for or in automatic correction (0 without that stage)."""
        if self.correction is None:
            return 0
        return self.correction.queued_count() + (self.correcting_id() is not None)

    def is_busy(self) -> bool:
        """True while any record is queued or running for OCR, or being corrected."""
        return bool(self._active) or self.correcting_id() is not None

    def enqueue(self, record_ids: list[int]) -> int:
        """Queue records for OCR in the given order (duplicates ignored). Returns how many."""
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
        """Queue every record waiting for OCR, first in first out."""
        return self.enqueue(self.processing.pending_ids())

    def resume_interrupted(self) -> list[int]:
        """After a crash: re-queue records left half-done, then start both queues."""
        recovered = self.processing.recover_interrupted()
        threading.Thread(target=self.processing.remove_leftovers, name="leftovers",
                         daemon=True).start()
        self.enqueue_pending()
        self.start_correction()
        return recovered

    def start_correction(self) -> None:
        """Start the correction thread (after crash recovery has run)."""
        if self.correction is None or (self._thread is not None and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = _CorrectionThread(self.correction, self.gate, self._signals,
                                         self._wake, self._stop)
        self._thread.start()

    def wake_correction(self) -> None:
        """Tell the correction thread there may be new work."""
        self._wake.set()

    def _on_finished(self, record_id: int, status: str) -> None:
        self._active.discard(record_id)
        self._wake.set()
        self.job_finished.emit(record_id, status)
        self.queue_changed.emit()

    def _on_correction_started(self, record_id: int) -> None:
        self.correction_started.emit(record_id)
        self.queue_changed.emit()

    def _on_correction_finished(self, record_id: int, state: str) -> None:
        self.correction_finished.emit(record_id, state)
        self.queue_changed.emit()

    def shutdown(self, wait_ms: int = 30000) -> bool:
        """Stop between pages and questions and wait. Unfinished records resume next start."""
        self._cancel.set()
        self.pool.clear()
        done = self.pool.waitForDone(wait_ms)
        self._stop.set()
        self._wake.set()
        self.gate.close()  # a question in progress ends at once
        if self._thread is not None:
            self._thread.join(max(1.0, wait_ms / 1000))
            done = done and not self._thread.is_alive()
        return done

    def wait(self, wait_ms: int = 600000) -> bool:
        """Block until the OCR queue is empty (tests and shutdown)."""
        return self.pool.waitForDone(wait_ms)

    def wait_corrected(self, timeout_s: float = 600.0) -> bool:
        """Block until no record waits for or is in correction (tests)."""
        if self.correction is None:
            return True
        stop_at = threading.Event()
        waited = 0.0
        while waited < timeout_s:
            if self.correction.queued_count() == 0 and self.correcting_id() is None \
                    and not self._active:
                return True
            self._wake.set()
            stop_at.wait(0.05)
            waited += 0.05
        return False

