"""Paths and bootstrap settings.

Resolves where things live in development (running from the repo) and in the PyInstaller
bundle, finds the Tesseract and LibreOffice executables and the optional language-model
pack, and keeps the small per-machine
``config.json`` that says where the archive is. Every other setting lives in the archive's
SQLite database (see :mod:`app.services.settings_service`).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from app.fsutil import atomic_write_text

APP_DIR_NAME = "ArchiveScan"
CONFIG_FILE = "config.json"
DB_FILE = "archivescan.db"
IS_WINDOWS = sys.platform == "win32"
AI_MODEL_FILE = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
AI_RUNTIME_FILES = ("llama.dll", "ggml.dll", "ggml-base.dll")


def is_frozen() -> bool:
    """Return True when running from the PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Folder holding read-only bundled files (resources, migrations, Tesseract).

    In development this is the repository root; in the PyInstaller one-folder build it is
    the ``_internal`` folder next to the executable.
    """
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def resources_dir() -> Path:
    """Folder with icons, translations and the Word template."""
    return bundle_root() / "resources"


def migrations_dir() -> Path:
    """Folder with the numbered SQL migration files."""
    return bundle_root() / "app" / "data" / "migrations"


def user_data_dir() -> Path:
    """Per-user writable folder for config.json and logs.

    ``ARCHIVESCAN_HOME`` overrides it (used by tests and portable setups).
    """
    override = os.environ.get("ARCHIVESCAN_HOME")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / APP_DIR_NAME


def log_dir() -> Path:
    """Folder for the rotating log file."""
    return user_data_dir() / "logs"


def default_archive_root() -> Path:
    """Default archive folder: Public Documents on Windows so every staff login can reach it."""
    if IS_WINDOWS:
        public = os.environ.get("PUBLIC")
        if public:
            return Path(public) / "Documents" / "ArchiveScan"
    return Path.home() / "ArchiveScan"


def _exe(name: str) -> str:
    return f"{name}.exe" if IS_WINDOWS else name


def find_tesseract() -> Path | None:
    """Locate tesseract: env override, bundled copy, vendor/ copy, PATH, usual install folders."""
    candidates: list[Path] = []
    override = os.environ.get("ARCHIVESCAN_TESSERACT")
    if override:
        candidates.append(Path(override))
    candidates.append(bundle_root() / "tesseract" / _exe("tesseract"))
    candidates.append(bundle_root() / "vendor" / "tesseract" / _exe("tesseract"))
    on_path = shutil.which("tesseract")
    if on_path:
        candidates.append(Path(on_path))
    if IS_WINDOWS:
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")):
            if base:
                candidates.append(Path(base) / "Tesseract-OCR" / "tesseract.exe")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(Path(local) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def find_tessdata(tesseract: Path | None) -> Path | None:
    """Return the tessdata folder that sits next to ``tesseract``, if there is one.

    Returning None lets Tesseract use its compiled-in default (normal on Linux/macOS).
    """
    if tesseract is None:
        return None
    sibling = tesseract.parent / "tessdata"
    return sibling if sibling.is_dir() else None


@dataclass(frozen=True)
class AiPack:
    """The optional language-model pack: llama.cpp runtime DLLs and the model file."""

    runtime: Path
    model: Path


def find_ai_pack() -> AiPack | None:
    """The installed ``ai`` folder (installer component), or ``vendor/ai`` in development."""
    for base in (bundle_root() / "ai", bundle_root() / "vendor" / "ai"):
        runtime, model = base / "runtime", base / "model" / AI_MODEL_FILE
        if model.is_file() and all((runtime / name).is_file() for name in AI_RUNTIME_FILES):
            return AiPack(runtime, model)
    return None


def self_command(*args: str) -> tuple[list[str], Path | None]:
    """Command (and working folder) that starts a helper process of this program:
    ``ArchiveScanOCR.exe <args>`` when installed, ``python -m app.main <args>`` from source."""
    if is_frozen():
        return [sys.executable, *args], None
    return [sys.executable, "-m", "app.main", *args], bundle_root()


def find_soffice() -> Path | None:
    """Locate LibreOffice's ``soffice`` for the optional legacy .doc export."""
    candidates: list[Path] = []
    override = os.environ.get("ARCHIVESCAN_SOFFICE")
    if override:
        candidates.append(Path(override))
    on_path = shutil.which("soffice")
    if on_path:
        candidates.append(Path(on_path))
    if IS_WINDOWS:
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)")):
            if base:
                candidates.append(Path(base) / "LibreOffice" / "program" / "soffice.exe")
    elif sys.platform == "darwin":
        candidates.append(Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


@dataclass
class BootstrapConfig:
    """Machine-level settings needed before the archive database can be opened."""

    archive_root: str
    ui_language: str = "en"
    watch_folder: str = ""  # the scanner's folder: new scans are imported from it; "" off
    queue_view: str = "slides"  # how this user likes the work queue: "slides" or "list"
    review_loupe: bool = True   # the loupe over the scan in Review

    @property
    def archive_path(self) -> Path:
        """The archive root as a Path."""
        return Path(self.archive_root)

    @property
    def db_path(self) -> Path:
        """Location of the archive's SQLite database."""
        return self.archive_path / DB_FILE

    @classmethod
    def load(cls) -> BootstrapConfig:
        """Read config.json, falling back to defaults for anything missing or unreadable."""
        path = user_data_dir() / CONFIG_FILE
        data: dict[str, object] = {}
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        root = os.environ.get("ARCHIVESCAN_ARCHIVE_ROOT") or data.get("archive_root")
        return cls(
            archive_root=str(root or default_archive_root()),
            ui_language=str(data.get("ui_language", "en")),
            watch_folder=str(data.get("watch_folder", "") or ""),
            queue_view="list" if data.get("queue_view") == "list" else "slides",
            review_loupe=data.get("review_loupe") is not False,
        )

    def save(self) -> None:
        """Write config.json atomically."""
        path = user_data_dir() / CONFIG_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps(asdict(self), indent=2))
