"""Wires the services together for one archive folder."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app import config
from app.data.db import Database
from app.engine.ocr.base import EngineUnavailableError, OcrEngine
from app.services.auth_service import AuthService
from app.services.checking_service import CheckingService
from app.services.correction import CorrectionService
from app.services.document_service import DocumentService
from app.services.export_service import ExportService
from app.services.glance_service import GlanceService
from app.services.licence_service import LicenceService
from app.services.page_service import PageService
from app.services.processing import ProcessingService
from app.services.redaction_service import RedactionService
from app.services.settings_service import SettingsService

log = logging.getLogger(__name__)


def default_engine() -> OcrEngine:
    """The bundled/installed Tesseract engine."""
    from app.engine.ocr.tesseract_engine import TesseractEngine

    return TesseractEngine()


@dataclass
class Services:
    """Everything the UI needs, bound to one archive."""

    archive_root: Path
    db: Database
    auth: AuthService
    settings: SettingsService
    documents: DocumentService
    processing: ProcessingService
    exports: ExportService
    correction: CorrectionService
    pages: PageService
    redactions: RedactionService
    licence: LicenceService
    checking: CheckingService
    glances: GlanceService

    def engine_status(self) -> tuple[bool, str]:
        """(ready, description) for the status bar and Settings."""
        try:
            engine = self.processing.engine
            missing = engine.check_languages("eng+fil+ceb")
            label = engine.version()
            if missing:
                return False, f"{label}; missing language data: {', '.join(missing)}"
            return True, label
        except EngineUnavailableError as exc:
            return False, str(exc)


def open_archive(archive_root: Path,
                 engine_factory: Callable[[], OcrEngine] = default_engine) -> Services:
    """Create the archive folder if needed, migrate the database and build the services."""
    archive_root = Path(archive_root)
    archive_root.mkdir(parents=True, exist_ok=True)
    db = Database(archive_root / config.DB_FILE)
    version = db.migrate()
    log.info("Archive opened (schema version %d)", version)
    licence = LicenceService(db)
    documents = DocumentService(db, archive_root, licence=licence)
    settings = SettingsService(db)
    template = config.resources_dir() / "lgu_template.docx"
    return Services(
        archive_root=archive_root, db=db, auth=AuthService(db), settings=settings,
        documents=documents,
        processing=ProcessingService(db, documents, settings, engine_factory),
        exports=ExportService(documents, template if template.is_file() else None,
                              settings=settings),
        correction=CorrectionService(db, documents, settings=settings),
        pages=PageService(db, documents),
        redactions=RedactionService(db, documents, settings),
        licence=licence,
        checking=CheckingService(db),
        glances=GlanceService(documents),
    )
