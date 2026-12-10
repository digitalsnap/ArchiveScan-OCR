"""Import new scans from the scanner's folder.

A computer can watch the folder its scanner saves to (Settings › This computer). Every few
seconds the folder's own files (not its subfolders) are looked at. A scan is taken when it
has stopped changing (same size and time over two looks, a few seconds apart), so a file
the scanner is still writing is left alone. Each file becomes one record, read in turn
like any import, and is then moved into the folder's ``Imported`` subfolder.

A file whose fingerprint (SHA-256) is already an original of a record, deleted ones
included, is not imported again: it is only moved. So a file that could not be moved (open
in another program) is never imported twice. A file that cannot be read as a scan is
reported once and left where it is until it changes.

The watching runs on a thread of its own: the screens never wait for the folder (a network
share can be slow). File names can be people's names: they are shown to staff but never
written to the log.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from app.data.models import Record, User
from app.engine import imageio
from app.fsutil import sha256_file
from app.services.document_service import DocumentService, RecordMetadata
from app.services.errors import ServiceError, ValidationError
from app.services.licence_service import LicenceError
from app.services.settings_service import SettingsService

log = logging.getLogger(__name__)

POLL_S = 5.0          # how often the folder is looked at
SETTLE_S = 3.0        # a file unchanged this long (and over two looks) is complete
IMPORTED = "Imported"  # subfolder the imported scans are moved to
TEMPORARY = (".tmp", ".part", ".partial", ".crdownload", ".download")
VIA = "scanner_folder"


def check_folder(folder: str, archive_root: Path) -> Path | None:
    """The scanner folder to watch (None: not watching), or ValidationError."""
    if not folder.strip():
        return None
    path = Path(folder.strip()).expanduser()
    try:
        resolved = path.resolve()
        root = archive_root.resolve()
    except OSError as exc:
        raise ValidationError("watch_folder_missing") from exc
    if not resolved.is_dir():
        raise ValidationError("watch_folder_missing")
    if resolved == root or root in resolved.parents:
        raise ValidationError("watch_folder_in_archive")
    return resolved


def _candidate(name: str) -> bool:
    lower = name.lower()
    return (not name.startswith(("~", ".")) and not lower.endswith(TEMPORARY)
            and imageio.is_supported(Path(name)))


class FolderWatch:
    """Which files in a folder are new scans ready to import (no importing, no threads)."""

    def __init__(self, folder: Path, clock: Callable[[], float] = time.monotonic) -> None:
        self.folder = folder
        self.clock = clock
        self._seen: dict[Path, tuple[int, int, float, int]] = {}  # size, time, since, looks
        self._failed: dict[Path, tuple[int, int]] = {}  # unreadable: skipped until changed

    def ready(self) -> list[Path]:
        """Files that stopped changing, oldest first (raises OSError if the folder is gone)."""
        now = self.clock()
        found: dict[Path, tuple[int, int]] = {}
        with os.scandir(self.folder) as entries:
            for entry in entries:
                if entry.is_file() and _candidate(entry.name):
                    stat = entry.stat()
                    found[Path(entry.path)] = (stat.st_size, stat.st_mtime_ns)
        ready = []
        for path, state in sorted(found.items(), key=lambda item: (item[1][1], item[0].name)):
            if self._failed.get(path) == state:
                continue
            seen = self._seen.get(path)
            if seen is None or seen[:2] != state:
                self._seen[path] = (*state, now, 1)
                continue
            self._seen[path] = (*state, seen[2], seen[3] + 1)
            if state[0] > 0 and now - seen[2] >= SETTLE_S:
                ready.append(path)
        for path in set(self._seen) - set(found):
            del self._seen[path]
        for path in set(self._failed) - set(found):
            del self._failed[path]
        return ready

    def failed(self, path: Path) -> None:
        """``path`` cannot be imported as it is: leave it until it changes."""
        try:
            stat = path.stat()
        except OSError:
            return
        self._failed[path] = (stat.st_size, stat.st_mtime_ns)
        self._seen.pop(path, None)

    def done(self, path: Path) -> None:
        """``path`` was imported (or was already) and moved away."""
        self._seen.pop(path, None)
        self._failed.pop(path, None)


def move_to_imported(path: Path) -> Path:
    """Move a scan into its folder's ``Imported`` subfolder (a free name: "name (2).pdf")."""
    target_dir = path.parent / IMPORTED
    target_dir.mkdir(exist_ok=True)
    target = target_dir / path.name
    n = 2
    while target.exists():
        target = target_dir / f"{path.stem} ({n}){path.suffix}"
        n += 1
    os.replace(path, target)
    return target


class ScannerImport:
    """Turns one ready scan into a record and moves it to ``Imported``."""

    def __init__(self, documents: DocumentService, settings: SettingsService) -> None:
        self.documents = documents
        self.settings = settings

    def take(self, actor: User, path: Path) -> Record | None:
        """Import ``path`` (None: it already is an original of a record) and move it.

        Raises ServiceError when the file cannot be imported; OSError when it cannot be read
        now (try again later). A file imported but not moved stays where it is.
        """
        record = None
        if self.documents.record_with_original(sha256_file(path)) is None:
            meta = RecordMetadata(title=path.stem[:200], language=self.settings.load().languages)
            record = self.documents.import_record(actor, [path], meta, via=VIA)
        try:
            move_to_imported(path)
        except OSError:
            log.warning("a scan imported from the scanner folder could not be moved")
        return record


class FolderWatcher(QObject):
    """Watches the scanner folder on a thread of its own while someone is signed in."""

    imported = Signal(list)       # ids of new records, oldest first
    problem = Signal(str, str)    # message code, file name ("" for the folder itself)

    def __init__(self, documents: DocumentService, settings: SettingsService,
                 parent: QObject | None = None, poll_s: float = POLL_S) -> None:
        super().__init__(parent)
        self.importer = ScannerImport(documents, settings)
        self.poll_s = poll_s
        self._lock = threading.Lock()
        self._folder: Path | None = None
        self._watch: FolderWatch | None = None
        self._actor: User | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._folder_missing = False
        self._licence_blocked = False  # said once until scans can be imported again

    @property
    def folder(self) -> Path | None:
        """The folder being watched (None: none)."""
        return self._folder

    def set_folder(self, folder: Path | None) -> None:
        """Watch ``folder`` from now on (None: stop watching)."""
        with self._lock:
            if folder != self._folder:
                self._folder = folder
                self._watch = FolderWatch(folder) if folder else None
                self._folder_missing = False
        self._wake.set()

    def start(self, actor: User) -> None:
        """Import as ``actor`` (the signed-in user) until :meth:`stop`."""
        with self._lock:
            self._actor = actor
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="scanner-folder",
                                            daemon=True)
            self._thread.start()
        self._wake.set()

    def stop(self, wait_s: float = 5.0) -> None:
        """Stop watching (at sign-out and when the program closes)."""
        with self._lock:
            self._actor = None
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(wait_s)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self.poll_s)
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                self.poll()
            except Exception:  # never let the thread die: try again next time
                log.exception("watching the scanner folder failed")

    def poll(self) -> list[int]:
        """Look once and import what is ready (the thread calls this; tests may too)."""
        with self._lock:
            watch, actor = self._watch, self._actor
        if watch is None or actor is None:
            return []
        try:
            ready = watch.ready()
        except OSError:
            if not self._folder_missing:
                self._folder_missing = True
                self.problem.emit("watch_folder_missing", "")
            return []
        self._folder_missing = False
        ids: list[int] = []
        for path in ready:
            if self._stop.is_set():
                break
            try:
                record = self.importer.take(actor, path)
            except LicenceError as exc:  # the scans wait in the folder until a licence
                if not self._licence_blocked:
                    self._licence_blocked = True
                    self.problem.emit(exc.code, "")
                break
            except ServiceError as exc:
                watch.failed(path)
                self.problem.emit(exc.code or "unexpected", path.name)
                continue
            except OSError:
                continue  # still being written or opened elsewhere: next time
            watch.done(path)
            self._licence_blocked = False
            if record is not None:
                ids.append(record.id)
        if ids:
            self.imported.emit(ids)
        return ids
