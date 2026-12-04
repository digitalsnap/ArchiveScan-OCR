"""Word, text and legacy .doc export."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_COLOR_INDEX

from app.config import resources_dir
from app.engine.document import Block, EditableDocument, Run
from app.engine.exporters import doc_converter
from app.engine.exporters.docx_exporter import DocxMetadata, clean_text, export_docx
from app.engine.exporters.txt_exporter import export_txt
from app.fsutil import TMP_MARKER

TEMPLATE = resources_dir() / "lgu_template.docx"


@pytest.fixture
def document() -> EditableDocument:
    return EditableDocument([
        Block("heading", [Run("CERTIFICATION", "0:0")], level=1),
        Block("paragraph", [Run("This is to certify that ", None), Run("Juan", "0:5", True),
                            Run(" Dela Cruz was born.", None)]),
        Block("table", rows=[["No.", "Name"], ["1", "Maria Santos"]]),
        Block("page_break"),
        Block("paragraph", [Run("Ikalawang pahina, Parañaque.", "1:0")]),
    ])


@pytest.fixture
def meta() -> DocxMetadata:
    return DocxMetadata(title="Birth certification", ref_no="LCR-2024-0001",
                        doc_type="Certification", office="Civil Registrar",
                        doc_date="2024-03-01", tags=["birth", "lcr"], language="eng+fil",
                        status="needs_review", author="encoder1", version=3)


def _highlighted(path: Path) -> list[str]:
    doc = Document(str(path))
    return [r.text for p in doc.paragraphs for r in p.runs
            if r.font.highlight_color == WD_COLOR_INDEX.YELLOW]


def test_docx_has_structure_properties_and_highlights(tmp_path, document, meta) -> None:
    out = export_docx(document, tmp_path / "out.docx", meta, template=TEMPLATE)
    doc = Document(str(out))
    styles = [(p.style.name, p.text) for p in doc.paragraphs if p.text]
    assert ("Heading 1", "CERTIFICATION") in styles
    assert ("Normal", "This is to certify that Juan Dela Cruz was born.") in styles
    assert ("Normal", "Ikalawang pahina, Parañaque.") in styles
    assert doc.tables[0].cell(1, 1).text == "Maria Santos"
    assert 'w:br w:type="page"' in doc.element.xml
    props = doc.core_properties
    assert (props.title, props.identifier, props.subject, props.category) == (
        "Birth certification", "LCR-2024-0001", "Certification", "Civil Registrar")
    assert props.keywords == "birth; lcr"
    assert props.version == "3" and props.content_status == "needs_review"
    assert "Document date: 2024-03-01" in props.comments
    assert _highlighted(out) == ["Juan"]
    assert not list(tmp_path.glob(f"{TMP_MARKER}*"))


def test_kept_line_breaks_become_word_line_breaks(tmp_path, meta) -> None:
    doc = EditableDocument([Block("paragraph", [Run("Republika ng Pilipinas"), Run("\n"),
                                                Run("Bayan ng San Isidro")])])
    out = export_docx(doc, tmp_path / "lines.docx", meta, template=TEMPLATE)
    para = Document(str(out)).paragraphs[0]
    assert "<w:br/>" in para._p.xml
    assert para.text == "Republika ng Pilipinas\nBayan ng San Isidro"


def test_approved_export_has_no_highlights(tmp_path, document, meta) -> None:
    out = export_docx(document, tmp_path / "approved.docx", meta, highlight_weak=False,
                      template=TEMPLATE)
    assert _highlighted(out) == []


def test_docx_without_template_still_works(tmp_path, document, meta) -> None:
    out = export_docx(document, tmp_path / "plain.docx", meta, template=None)
    assert Document(str(out)).paragraphs[0].text == "CERTIFICATION"


def test_template_body_is_not_copied(tmp_path, meta) -> None:
    out = export_docx(EditableDocument([Block("paragraph", [Run("Only line")])]),
                      tmp_path / "one.docx", meta, template=TEMPLATE)
    assert [p.text for p in Document(str(out)).paragraphs] == ["Only line"]


def test_control_characters_are_removed() -> None:
    assert clean_text("A\x00B\x0bC\tD\n") == "ABC\tD\n"


def test_txt_export_uses_crlf_and_page_markers(tmp_path, document) -> None:
    out = export_txt(document, tmp_path / "out.txt")
    raw = out.read_bytes()
    assert b"\r\n" in raw and b"\n\n" not in raw.replace(b"\r\n", b"")
    text = raw.decode("utf-8")
    assert "--- Page 2 ---" in text and "Parañaque" in text


def test_doc_conversion_reports_missing_libreoffice(tmp_path, monkeypatch, document, meta):
    monkeypatch.setattr(doc_converter, "find_libreoffice", lambda: None)
    assert not doc_converter.libreoffice_available()
    docx = export_docx(document, tmp_path / "x.docx", meta, template=TEMPLATE)
    with pytest.raises(doc_converter.DocConversionError):
        doc_converter.convert_docx_to_doc(docx, tmp_path / "x.doc")


@pytest.mark.skipif(not doc_converter.libreoffice_available(), reason="LibreOffice not installed")
def test_doc_conversion_with_libreoffice(tmp_path, document, meta) -> None:
    docx = export_docx(document, tmp_path / "x.docx", meta, template=TEMPLATE)
    out = doc_converter.convert_docx_to_doc(docx, tmp_path / "x.doc")
    assert out.read_bytes()[:8] == bytes.fromhex("D0CF11E0A1B11AE1")  # OLE2 header
