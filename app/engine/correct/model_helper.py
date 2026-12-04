"""Talks to the language-model helper process (``ArchiveScanOCR.exe --ai-worker``).

Why a separate process: the model runtime holds Python's lock while it works, which would
freeze the window if it ran in a thread, and a stuck process can always be ended safely.
The helper runs at below-normal priority with a limited number of threads, loads the model
once (memory-mapped) and is closed again after a few idle minutes to give the memory back.

Only question/answer JSON passes through the pipes; nothing is written to disk or logged.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import queue
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app import config
from app.engine.correct.base import Chooser, ChooserStopped, Question
from app.engine.correct.llama_corrector import EXIT_LOAD_FAILED, EXIT_MISSING

log = logging.getLogger(__name__)
START_TIMEOUT_S = 180.0  # first load reads ~1 GB from disk; old hard disks are slow
ANSWER_TIMEOUT_S = 30.0
SLOW_AVERAGE_S = 8.0     # slower than this per question: too slow for this PC
SLOW_AFTER = 3           # answers to average before judging speed (the first is not counted)
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
_EOF = object()

Command = Callable[[Path, Path, int], tuple[list[str], Path | None]]


def default_command(runtime: Path, model: Path, threads: int) -> tuple[list[str], Path | None]:
    """This program started as the helper."""
    return config.self_command("--ai-worker", str(runtime), str(model), str(threads))


def _process_kwargs() -> dict:
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info,
            "creationflags": subprocess.CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS}


class ModelHelper(Chooser):
    """A :class:`Chooser` backed by the helper process. Not thread-safe: one owner only."""

    def __init__(self, runtime: Path, model: Path, threads: int,
                 command: Command = default_command, start_timeout: float = START_TIMEOUT_S,
                 answer_timeout: float = ANSWER_TIMEOUT_S,
                 slow_average_s: float = SLOW_AVERAGE_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.runtime = runtime
        self.model = model
        self.threads = threads
        self.name = model.stem
        self._command = command
        self.start_timeout = start_timeout
        self.answer_timeout = answer_timeout
        self.slow_average_s = slow_average_s
        self.clock = clock
        self._proc: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._next_id = 0
        self._times: list[float] = []
        self.last_used = clock()
        self.load_seconds: float | None = None
        self.too_slow = False

    @property
    def running(self) -> bool:
        """True while the helper process is alive."""
        return self._proc is not None and self._proc.poll() is None

    def average_seconds(self) -> float | None:
        """Average seconds per answer, leaving out the first (warm-up) one."""
        later = self._times[1:]
        return sum(later) / len(later) if later else None

    def idle_for(self) -> float:
        """Seconds since the last answer (or start)."""
        return self.clock() - self.last_used

    # ----------------------------------------------------------------- process
    def start(self) -> None:
        """Start the helper and wait until the model is loaded. Raises ChooserStopped."""
        if self.running:
            return
        self.close()
        args, cwd = self._command(self.runtime, self.model, self.threads)
        try:
            self._proc = subprocess.Popen(
                args, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, encoding="utf-8", bufsize=1, **_process_kwargs())
        except OSError as exc:
            raise ChooserStopped("model_missing") from exc
        self._lines = queue.Queue()
        threading.Thread(target=self._read, args=(self._proc, self._lines), daemon=True,
                         name="model-helper-reader").start()
        started = self.clock()
        reply = self._receive(self.start_timeout, "model_start")
        if not reply.get("ready"):
            self.close()
            code = reply.get("code")
            log.warning("The language model could not be loaded (%s)",
                        str(reply.get("error", "no reason given"))[:60])
            raise ChooserStopped(code if code in ("model_missing", "model_load_failed")
                                 else "model_load_failed")
        self.load_seconds = self.clock() - started
        self.last_used = self.clock()

    @staticmethod
    def _read(proc: subprocess.Popen, lines: queue.Queue) -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                lines.put(line)
        except (OSError, ValueError):
            pass
        lines.put(_EOF)

    def _receive(self, timeout: float, timeout_code: str) -> dict:
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            self.close()
            raise ChooserStopped(timeout_code) from None
        if line is _EOF:
            code = self._exit_code()
            self.close()
            raise ChooserStopped("model_missing" if code == EXIT_MISSING
                                 else "model_load_failed" if code == EXIT_LOAD_FAILED
                                 else "model_crashed")
        try:
            return json.loads(line)
        except ValueError:
            self.close()
            raise ChooserStopped("model_crashed") from None

    def _exit_code(self) -> int | None:
        if self._proc is None:
            return None
        try:
            return self._proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            return None

    def close(self) -> None:
        """End the helper (closing its input lets it exit by itself; then it is killed)."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
            proc.wait(timeout=3)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=5)

    # ----------------------------------------------------------------- questions
    def choose(self, question: Question) -> str:
        """Ask the model; returns one of the options. Raises ChooserStopped."""
        if self.too_slow:
            raise ChooserStopped("model_slow")
        self.start()
        assert self._proc is not None and self._proc.stdin is not None
        self._next_id += 1
        job = {"id": self._next_id, "context": question.context,
               "options": list(question.options)}
        started = self.clock()
        try:
            self._proc.stdin.write(json.dumps(job, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
        except (OSError, ValueError):
            self.close()
            raise ChooserStopped("model_crashed") from None
        reply = self._receive(self.answer_timeout, "model_timeout")
        self.last_used = self.clock()
        self._times.append(self.last_used - started)
        average = self.average_seconds()
        if len(self._times) > SLOW_AFTER and average is not None \
                and average > self.slow_average_s:
            self.too_slow = True
        answer = reply.get("answer")
        if reply.get("id") != job["id"] or answer not in question.options:
            return question.options[0]
        return answer
