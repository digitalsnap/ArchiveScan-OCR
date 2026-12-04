"""Write a record's output files (.docx, optional .doc and .txt) plus manifest.json.

Output goes to ``ArchiveRoot/records/<year>/<ref>/output/``. Weak words stay highlighted
until the record is approved. Exporting an approved record files it as ``archived``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app import APP_NAME, __version__
from app.data.models import FINAL_STATUSES, HAS_TEXT_STATUSES, Record, RecordStatus, User
from app.engine.exporters import doc_converter
from app.engine.exporters.docx_exporter import DocxMetadata, export_docx
from app.engine.exporters.txt_exporter import export_txt
from app.fsutil import TMP_MARKER, atomic_write_text, safe_name, sha256_file
from app.services.audit import AuditAction, write_audit
from app.services.auth_service import Permission, require
from app.services.common import iso, utcnow, write_outbox
from app.services.document_service import DocumentService
from app.services.errors import InvalidStateError, NotFoundError, ValidationError

FORMATS = ("docx", "doc", "txt")
MANIFEST = "manifest.json"


@dataclass
class ExportResult:
    """Files written by one export."""

    record: Record
    files: dict[str, Path]
    manifest: Path


class ExportService:
    """Exports records and writes their manifest."""

    def __init__(self, documents: DocumentService, template: Path | None = None) -> None:
        self.documents = documents
        self.db = documents.db
        self.template = template

    @staticmethod
    def available_formats() -> dict[str, bool]:
        """Which formats can be produced on this PC (.doc needs LibreOffice)."""
        return {"docx": True, "doc": doc_converter.libreoffice_available(), "txt": True}

    def output_dir(self, record: Record) -> Path:
        """Folder that receives the output files."""
        return self.documents.record_path(record) / "output"

    def export(self, actor: User, record_id: int,
               formats: tuple[str, ...] = ("docx",)) -> ExportResult:
        """Write the requested formats from the record's current version."""
        require(actor, Permission.EXPORT)
        wanted = tuple(dict.fromkeys(f for f in formats if f in FORMATS)) or ("docx",)
        if "doc" in wanted and not doc_converter.libreoffice_available():
            raise ValidationError("libreoffice_missing")
        record = self.documents.get_record(record_id)
        if record.status not in HAS_TEXT_STATUSES:
            raise InvalidStateError(status=str(record.status))
        version = self.documents.current_version(record_id)
        if version is None:
            raise NotFoundError(entity="version")

        out_dir = self.output_dir(record)
        base = safe_name(record.ref_no, fallback="record")
        final = record.status in FINAL_STATUSES
        files: dict[str, Path] = {}
        engine = self._engine_label(record_id)
        meta = DocxMetadata(
            title=record.title, ref_no=record.ref_no, doc_type=record.doc_type,
            office=record.office, doc_date=record.doc_date or "", tags=record.tags,
            language=record.language, status=str(record.status), author=actor.display_name,
            version=version.version_no,
            source_note=f"OCR: {engine}; {APP_NAME} {__version__}" if engine else "")
        docx_path = out_dir / f"{base}.docx"
        if "docx" in wanted or "doc" in wanted:
            export_docx(version.content, docx_path, meta, highlight_weak=not final,
                        template=self.template, image_root=self.documents.record_path(record))
            files["docx"] = docx_path
        if "doc" in wanted:
            files["doc"] = doc_converter.convert_docx_to_doc(docx_path, out_dir / f"{base}.doc")
        if "txt" in wanted:
            files["txt"] = export_txt(version.content, out_dir / f"{base}.txt")

        stamp = iso(utcnow())
        with self.db.transaction() as conn:
            current = self.documents._get(conn, record_id)
            if current.status == RecordStatus.APPROVED:
                current = self.documents.mark_archived(conn, actor, current)
            write_audit(conn, actor, AuditAction.EXPORT, "record", record.uuid,
                        {"ref_no": record.ref_no, "formats": sorted(files),
                         "version_no": version.version_no, "final": final}, at=stamp)
            write_outbox(conn, "export", record.uuid, current.version, "insert",
                         {"formats": sorted(files), "version_no": version.version_no}, stamp)
        manifest = self._write_manifest(current, actor, version.version_no, engine, stamp)
        return ExportResult(record=current, files=files, manifest=manifest)

    def _engine_label(self, record_id: int) -> str:
        pages = self.documents.pages(record_id)
        ocr = self.documents.latest_ocr(pages[0].id) if pages else None
        return ocr.engine if ocr else ""

    def _write_manifest(self, record: Record, actor: User, version_no: int, engine: str,
                        stamp: str) -> Path:
        """manifest.json: metadata plus the SHA-256 of every file in the record folder."""
        root = self.documents.record_path(record)
        originals = {p.source_file: p.source_sha256 for p in self.documents.pages(record.id)}
        entries = []
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            if path.name == MANIFEST or path.name.startswith(TMP_MARKER):
                continue
            rel = path.relative_to(root).as_posix()
            role = rel.split("/", 1)[0] if "/" in rel else "other"
            entries.append({"path": rel, "role": role, "bytes": path.stat().st_size,
                            "sha256": sha256_file(path)})
        manifest = {
            "generator": f"{APP_NAME} {__version__}",
            "exported_at": stamp,
            "exported_by": actor.username,
            "ocr_engine": engine,
            "record": {
                "uuid": record.uuid, "ref_no": record.ref_no, "title": record.title,
                "doc_type": record.doc_type, "office": record.office,
                "doc_date": record.doc_date, "tags": record.tags, "language": record.language,
                "status": str(record.status), "text_version": version_no,
                "approved_at": record.approved_at,
            },
            "originals_verified": all(
                e["sha256"] == originals.get(f"{record.record_dir}/{e['path']}")
                for e in entries if e["role"] == "original"),
            "files": entries,
        }
        path = root / "output" / MANIFEST
        atomic_write_text(path, json.dumps(manifest, indent=2, ensure_ascii=False))
        return path
