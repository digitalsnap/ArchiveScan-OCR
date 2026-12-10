"""Write a record's output files (.docx, optional .doc, .pdf and .txt) plus manifest.json.

Output goes to ``ArchiveRoot/records/<year>/<ref>/output/``. Weak words stay highlighted
until the record is approved. Exporting an approved record files it as ``archived``.

The Word file has one of two page layouts: ``flowing`` (paragraphs and tables to edit
freely) or ``mirror`` (each page its own picture with the text drawn back where it was
printed; see ``app.engine.mirror``). The mirror copy is built from the page pictures shown
in review, the words read on them and the reviewed text; a PDF page with its own text is
redrawn from the PDF. A mirror copy can also be written as a PDF, from the same pages.

An approved record can also be written as an archive PDF (PDF/A-3b): the page pictures
shown in review with the reviewed text invisible behind them, and the untouched original
scan files carried inside (see ``app.engine.exporters.archive_pdf``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from app import APP_NAME, __version__
from app.data.models import FINAL_STATUSES, HAS_TEXT_STATUSES, Record, RecordStatus, User
from app.engine import imageio
from app.engine.document import EditableDocument
from app.engine.exporters import doc_converter
from app.engine.exporters.archive_pdf import (
    ArchiveSource,
    Attachment,
    archive_pages,
    covered,
    export_archive_pdf,
)
from app.engine.exporters.docx_exporter import DocxMetadata, export_docx
from app.engine.exporters.mirror_docx import export_mirror_docx, footer_note
from app.engine.exporters.mirror_pdf import MirrorPdf
from app.engine.exporters.txt_exporter import export_txt
from app.engine.mirror import POINTS, MirrorSource, mirror_page, mirror_pages, preview
from app.engine.redact import redact_document
from app.fsutil import TMP_MARKER, atomic_write_text, safe_name, sha256_file
from app.services.audit import AuditAction, write_audit
from app.services.auth_service import Permission, require
from app.services.common import iso, utcnow, write_outbox
from app.services.document_service import DocumentService
from app.services.errors import (
    InvalidStateError,
    NotFoundError,
    OriginalChangedError,
    ValidationError,
)
from app.services.redaction_service import load_marks, stale_pages
from app.services.settings_service import SettingsService

FORMATS = ("docx", "doc", "pdf", "pdfa", "txt")  # pdf: mirror copies; pdfa: approved only
LAYOUTS = ("flowing", "mirror")
DEFAULT_DPI = 300  # a page picture that does not say its resolution
MANIFEST = "manifest.json"


@dataclass
class ExportResult:
    """Files written by one export."""

    record: Record
    files: dict[str, Path]
    manifest: Path


class ExportService:
    """Exports records and writes their manifest."""

    def __init__(self, documents: DocumentService, template: Path | None = None,
                 settings: SettingsService | None = None) -> None:
        self.documents = documents
        self.db = documents.db
        self.template = template
        self.settings = settings

    @staticmethod
    def available_formats() -> dict[str, bool]:
        """Which formats can be produced on this PC (.doc needs Microsoft Word or LibreOffice)."""
        return {"docx": True, "doc": doc_converter.available(), "pdf": True, "pdfa": True,
                "txt": True}

    def output_dir(self, record: Record) -> Path:
        """Folder that receives the output files."""
        return self.documents.record_path(record) / "output"

    def can_mirror(self, record_id: int) -> bool:
        """Whether a mirror copy can be made: every page has its picture and its reading."""
        pages = self.documents.pages(record_id)
        return bool(pages) and all(
            page.display_path and self.documents.abs_path(page.display_path).is_file()
            and self.documents.latest_ocr(page.id) is not None for page in pages)

    def export(self, actor: User, record_id: int, formats: tuple[str, ...] = ("docx",),
               layout: str = "flowing") -> ExportResult:
        """Write the requested formats from the record's current version, the Word file in
        the given page ``layout`` (see the module notes)."""
        require(actor, Permission.EXPORT)
        wanted = tuple(dict.fromkeys(f for f in formats if f in FORMATS)) or ("docx",)
        if layout not in LAYOUTS:
            raise ValidationError("layout_unknown")
        if "doc" in wanted and not doc_converter.available():
            raise ValidationError("doc_converter_missing")
        if "pdf" in wanted and layout != "mirror":
            raise ValidationError("pdf_needs_mirror")
        if layout == "mirror" and not self.can_mirror(record_id):
            raise ValidationError("mirror_unavailable")
        record = self.documents.get_record(record_id)
        if record.status not in HAS_TEXT_STATUSES:
            raise InvalidStateError(status=str(record.status))
        if "pdfa" in wanted:
            if record.status not in FINAL_STATUSES:
                raise ValidationError("pdfa_needs_approval")
            if not self.can_mirror(record_id):
                raise ValidationError("archive_pdf_unavailable")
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
        word = "docx" in wanted or "doc" in wanted
        if layout == "mirror":  # each page built once, for the Word file and the PDF
            pages = mirror_pages(self._mirror_sources(record_id), version.content)
            pdf = (MirrorPdf(meta, highlight_weak=not final, note=footer_note(self.template))
                   if "pdf" in wanted else None)
            if pdf is not None:
                pages = pdf.take(pages)
            if word:
                export_mirror_docx(pages, docx_path, meta, highlight_weak=not final,
                                   template=self.template)
                files["docx"] = docx_path
            else:
                for _ in pages:
                    pass
            if pdf is not None:
                files["pdf"] = pdf.save(out_dir / f"{base}.pdf")
        elif word:
            export_docx(version.content, docx_path, meta, highlight_weak=not final,
                        template=self.template, image_root=self.documents.record_path(record))
            files["docx"] = docx_path
        if "doc" in wanted:
            files["doc"] = doc_converter.convert_docx_to_doc(docx_path, out_dir / f"{base}.doc")
        if "txt" in wanted:
            files["txt"] = export_txt(version.content, out_dir / f"{base}.txt")
        if "pdfa" in wanted:
            files["pdfa"] = export_archive_pdf(
                archive_pages(self._archive_sources(record_id), version.content),
                out_dir / f"{base}-archive.pdf", meta,
                attachments=self._originals(record_id))

        stamp = iso(utcnow())
        with self.db.transaction() as conn:
            current = self.documents._get(conn, record_id)
            if current.status == RecordStatus.APPROVED:
                current = self.documents.mark_archived(conn, actor, current)
            write_audit(conn, actor, AuditAction.EXPORT, "record", record.uuid,
                        {"ref_no": record.ref_no, "formats": sorted(files),
                         "version_no": version.version_no, "final": final,
                         "layout": layout}, at=stamp)
            write_outbox(conn, "export", record.uuid, current.version, "insert",
                         {"formats": sorted(files), "version_no": version.version_no,
                          "layout": layout}, stamp)
        manifest = self._write_manifest(current, actor, version.version_no, engine, stamp,
                                        layout)
        return ExportResult(record=current, files=files, manifest=manifest)

    def export_redacted(self, actor: User, record_id: int) -> ExportResult:
        """A copy to release (FOI requests): a PDF and a Word file with every marked area
        blacked out of the page pictures and of the text (see :mod:`app.engine.redact`).

        The PDF is PDF/A-2b with no original attached; its pictures are packed again with
        the boxes burned in, so what was under them is not in the file. Text typed where
        nothing was read is left out of it. The Word copy leaves out pictures cut from
        pages that have marks. Neither carries the title, subject or tags (they may hold
        names): only "<ref> (redacted copy)".
        """
        require(actor, Permission.EXPORT)
        record = self.documents.get_record(record_id)
        if record.status not in FINAL_STATUSES:
            raise ValidationError("redaction_needs_approval")
        if not self.can_mirror(record_id):
            raise ValidationError("archive_pdf_unavailable")
        marks = load_marks(self.db, record_id)
        if not marks:
            raise ValidationError("redaction_no_marks")
        pages = self.documents.pages(record_id)
        stale = stale_pages(self.documents, record_id, marks)
        if stale:  # read again since: the boxes may miss what they were drawn over
            places = [n for n, page in enumerate(pages, 1) if page.id in stale]
            raise ValidationError("redaction_marks_stale", pages=", ".join(map(str, places)))
        version = self.documents.current_version(record_id)
        if version is None:
            raise NotFoundError(entity="version")
        words: dict[int, list] = {}
        boxes: dict[int, list[tuple[int, int, int, int]]] = {}
        for mark in marks:
            boxes.setdefault(mark.page_id, []).append(mark.box)
        hidden: set[str] = set()
        for n, page in enumerate(pages):
            ocr = self.documents.latest_ocr(page.id)
            words[n] = ocr.words if ocr else []
            page_boxes = boxes.get(page.id, [])
            hidden |= {f"{n}:{i}" for i, word in enumerate(words[n])
                       if page_boxes and covered(word, page_boxes)}
        terms = self.settings.load().redact_terms if self.settings is not None else []
        document, count = redact_document(version.content, hidden, words, terms)

        out_dir = self.output_dir(record)
        base = safe_name(record.ref_no, fallback="record")
        meta = DocxMetadata(title=f"{record.ref_no} (redacted copy)", ref_no=record.ref_no,
                            language=record.language, status=str(record.status),
                            author=actor.display_name, version=version.version_no)
        files = {
            "redacted_pdf": export_archive_pdf(
                archive_pages(self._archive_sources(record_id, boxes), document, typed=False),
                out_dir / f"{base}-redacted.pdf", meta, part=2),
            "redacted_docx": export_docx(
                document, out_dir / f"{base}-redacted.docx", meta, highlight_weak=False,
                template=self.template, image_root=self.documents.record_path(record)),
        }
        stamp = iso(utcnow())
        with self.db.transaction() as conn:
            current = self.documents._get(conn, record_id)
            write_audit(conn, actor, AuditAction.EXPORT, "record", record.uuid,
                        {"ref_no": record.ref_no, "formats": sorted(files),
                         "version_no": version.version_no, "final": True,
                         "marks": len(marks), "redacted": count}, at=stamp)
            write_outbox(conn, "export", record.uuid, current.version, "insert",
                         {"formats": sorted(files), "version_no": version.version_no},
                         stamp)
        manifest = self._write_manifest(current, actor, version.version_no,
                                        self._engine_label(record_id), stamp)
        return ExportResult(record=current, files=files, manifest=manifest)

    def mirror_preview(self, record_id: int, page_index: int,
                       document: EditableDocument) -> np.ndarray:
        """Page ``page_index`` of the record's mirror copy as a picture (RGB), the size of
        the page picture shown in review, so each word read sits where it is on that
        picture. ``document`` is the text as it is in review now, saved or not. Nothing is
        written. Takes a few seconds: call it off the GUI thread."""
        if not self.can_mirror(record_id):
            raise ValidationError("mirror_unavailable")
        sources = self._mirror_sources(record_id)
        if not 0 <= page_index < len(sources):
            raise NotFoundError(entity="page")
        page = mirror_page(sources, document, page_index)
        shown = self.documents.pages(record_id)[page_index].display_path
        assert shown is not None  # checked by can_mirror
        with Image.open(self.documents.abs_path(shown)) as picture:
            width, height = picture.size
        drawn = preview(page, width * POINTS / page.image_width)
        out = np.full((height, width, 3), 255, dtype=np.uint8)  # exactly the picture's size
        rows, cols = min(height, drawn.shape[0]), min(width, drawn.shape[1])
        out[:rows, :cols] = drawn[:rows, :cols, :3]
        return out

    def _mirror_sources(self, record_id: int) -> list[MirrorSource]:
        """Each page's words, steps and (loaded when its page is built) picture; the PDF
        original when the page's text came from it and the file is unchanged."""
        sources = []
        for page in self.documents.pages(record_id):
            ocr = self.documents.latest_ocr(page.id)
            assert ocr is not None and page.display_path  # checked by can_mirror
            shown = self.documents.abs_path(page.display_path)

            def picture(path: Path = shown, known: int | None = page.dpi
                        ) -> tuple[np.ndarray, int]:
                loaded = imageio.load_page(path, 0)
                return loaded.image, loaded.dpi or known or DEFAULT_DPI

            original = self.documents.abs_path(page.source_file)
            pdf = original if (not page.changed  # turned or split: drawn from its picture
                               and original.suffix.lower() in imageio.PDF_EXTENSIONS
                               and original.is_file()
                               and sha256_file(original) == page.source_sha256) else None
            sources.append(MirrorSource(ocr.words, picture, ocr.steps, pdf,
                                        page.source_page_index))
        return sources

    def _archive_sources(self, record_id: int,
                         redact: dict[int, list[tuple[int, int, int, int]]] | None = None
                         ) -> list[ArchiveSource]:
        """Each page's picture shown in review and the words read on it (``redact``: black
        boxes by page id, for a redacted copy)."""
        sources = []
        for page in self.documents.pages(record_id):
            ocr = self.documents.latest_ocr(page.id)
            assert ocr is not None and page.display_path  # checked by can_mirror
            sources.append(ArchiveSource(ocr.words, self.documents.abs_path(page.display_path),
                                         DEFAULT_DPI, list((redact or {}).get(page.id, []))))
        return sources

    def _originals(self, record_id: int) -> list[Attachment]:
        """Every original scan file of the record, checked against its fingerprint."""
        out: dict[str, Attachment] = {}
        for page in self.documents.pages(record_id, include_removed=True):
            if page.source_file in out:
                continue
            path = self.documents.abs_path(page.source_file)
            if not path.is_file() or sha256_file(path) != page.source_sha256:
                raise OriginalChangedError(page=page.page_no)
            out[page.source_file] = Attachment(path, Path(page.source_file).name,
                                               page.source_sha256)
        return list(out.values())

    def _engine_label(self, record_id: int) -> str:
        pages = self.documents.pages(record_id)
        ocr = self.documents.latest_ocr(pages[0].id) if pages else None
        return ocr.engine if ocr else ""

    def _write_manifest(self, record: Record, actor: User, version_no: int, engine: str,
                        stamp: str, layout: str = "flowing") -> Path:
        """manifest.json: metadata plus the SHA-256 of every file in the record folder."""
        root = self.documents.record_path(record)
        originals = {p.source_file: p.source_sha256
                     for p in self.documents.pages(record.id, include_removed=True)}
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
            "layout": layout,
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
