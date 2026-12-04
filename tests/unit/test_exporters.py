"""Word, text and legacy .doc export."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX, WD_LINE_SPACING
from docx.shared import Pt

from app.config import resources_dir
from app.engine.document import Block, EditableDocument, Run
from app.engine.exporters import doc_converter
from app.engine.exporters.docx_exporter import DocxMetadata, clean_text, export_docx
from app.engine.exporters.txt_exporter import export_txt
from app.engine.geometry import PageSetup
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


def test_automatic_changes_are_shaded_until_approved(tmp_path, meta) -> None:
    doc = EditableDocument([Block("paragraph", [Run("Bayan", "0:0"), Run(" "),
                                                Run("ng", "0:1", ai_from="nq"), Run(" "),
                                                Run("Esperansa", "0:2", True)])])
    out = export_docx(doc, tmp_path / "ai.docx", meta, template=TEMPLATE)
    runs = Document(str(out)).paragraphs[0].runs
    shaded = [r.text for r in runs if r._r.rPr is not None and "w:shd" in r._r.rPr.xml]
    assert shaded == ["ng"]
    changed = next(r for r in runs if r.text == "ng")._r.rPr.xml
    assert 'w:val="dotted"' in changed and "6A4FA3" in changed and "DDCFF4" in changed
    assert _highlighted(out) == ["Esperansa"]
    final = export_docx(doc, tmp_path / "final.docx", meta, highlight_weak=False,
                        template=TEMPLATE)
    assert "w:shd" not in Document(str(final)).paragraphs[0]._p.xml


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


def _measured() -> EditableDocument:
    """Two pages with paper, margins and spacing measured on the scan."""
    a4 = PageSetup(width=8.27, height=11.69, top=0.75, bottom=0.7, left=0.8, right=0.8)
    folio = PageSetup(width=8.5, height=13.0, top=1.2, bottom=1.0, left=1.0, right=0.9)
    return EditableDocument([
        Block("heading", [Run("CERTIFICATION")], level=1, space_before=0.0, line_spacing=16.5,
              alignment="left"),
        Block("paragraph", [Run("Body text")], space_before=12.5, line_spacing=16.5,
              first_indent=36.0, alignment="justify"),
        Block("paragraph", [Run("MARIA"), Run("\n"), Run("Registrar")], space_before=43.0,
              line_spacing=16.5, indent=336.0, alignment="left"),
        Block("table", rows=[["No.", "Name"], ["1", "Maria"]], space_before=14.0,
              column_widths=[72.0, 216.0]),
        Block("page_break", page=1),
        Block("paragraph", [Run("Second page")], page=1, space_before=0.0),
    ], [a4, folio])


def test_measured_pages_get_their_paper_and_margins(tmp_path, meta) -> None:
    out = export_docx(_measured(), tmp_path / "pages.docx", meta, template=TEMPLATE)
    doc = Document(str(out))
    assert len(doc.sections) == 2
    first, second = doc.sections
    sizes = [(s.page_width.inches, s.page_height.inches, s.top_margin.inches,
              s.bottom_margin.inches, s.left_margin.inches, s.right_margin.inches)
             for s in doc.sections]
    assert sizes[0] == pytest.approx((8.27, 11.69, 0.75, 0.7, 0.8, 0.8), abs=0.002)
    assert sizes[1] == pytest.approx((8.5, 13.0, 1.2, 1.0, 1.0, 0.9), abs=0.002)
    assert first.footer_distance.inches == pytest.approx(0.35, abs=0.002)  # within the margin
    assert "scanned original" in first.footer.paragraphs[0].text
    assert second.footer.is_linked_to_previous  # the template's footer on every page
    assert 'w:type="page"' not in doc.element.xml  # sections start the new pages


def test_measured_spacing_indents_and_alignment(tmp_path, meta) -> None:
    out = export_docx(_measured(), tmp_path / "spacing.docx", meta, template=TEMPLATE)
    doc = Document(str(out))
    paragraphs = {p.text: p for p in doc.paragraphs if p.text}
    title = paragraphs["CERTIFICATION"]
    assert title.alignment == WD_ALIGN_PARAGRAPH.LEFT  # measured, not the style's centring
    fmt = title.paragraph_format
    assert (fmt.space_before, fmt.space_after) == (Pt(0), Pt(0))
    assert (fmt.line_spacing, fmt.line_spacing_rule) == (Pt(16.5), WD_LINE_SPACING.AT_LEAST)
    body = paragraphs["Body text"]
    assert body.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert (body.paragraph_format.space_before, body.paragraph_format.first_line_indent) == (
        Pt(12.5), Pt(36))
    assert paragraphs["MARIA\nRegistrar"].paragraph_format.left_indent == Pt(336)
    table = doc.tables[0]
    assert [c.width for c in table.columns] == [Pt(72), Pt(216)]
    spacer = table._tbl.getprevious()  # the space above the table
    assert spacer.xpath("string(.//w:spacing/@w:line)") == "280"  # 14 pt, exactly


def test_unmeasured_document_keeps_the_template_page(tmp_path, document, meta) -> None:
    out = export_docx(document, tmp_path / "old.docx", meta, template=TEMPLATE)
    doc = Document(str(out))
    assert len(doc.sections) == 1 and doc.sections[0].left_margin.inches == pytest.approx(1.0)
    body = next(p for p in doc.paragraphs if p.text.startswith("This is"))
    assert body.paragraph_format.space_before is None
    assert body.paragraph_format.line_spacing is None


def test_control_characters_are_removed() -> None:
    assert clean_text("A\x00B\x0bC\tD\n") == "ABC\tD\n"


def test_txt_export_uses_crlf_and_page_markers(tmp_path, document) -> None:
    out = export_txt(document, tmp_path / "out.txt")
    raw = out.read_bytes()
    assert b"\r\n" in raw and b"\n\n" not in raw.replace(b"\r\n", b"")
    text = raw.decode("utf-8")
    assert "--- Page 2 ---" in text and "Parañaque" in text


OLE2_HEADER = bytes.fromhex("D0CF11E0A1B11AE1")  # every Word 97-2003 .doc starts with it


def test_doc_conversion_reports_missing_word_and_libreoffice(tmp_path, monkeypatch, document,
                                                             meta) -> None:
    monkeypatch.setattr(doc_converter, "find_libreoffice", lambda: None)
    monkeypatch.setattr(doc_converter, "find_word", lambda: None)
    assert not doc_converter.available()
    docx = export_docx(document, tmp_path / "x.docx", meta, template=TEMPLATE)
    with pytest.raises(doc_converter.DocConversionError):
        doc_converter.convert_docx_to_doc(docx, tmp_path / "x.doc")


@pytest.mark.parametrize(("word", "word_fails", "libreoffice", "expected"), [
    (True, False, True, ["word"]),
    (True, True, True, ["word", "libreoffice"]),
    (False, False, True, ["libreoffice"]),
    (True, True, False, ["word", "error"]),
])
def test_doc_conversion_uses_word_first(tmp_path, monkeypatch, word, word_fails, libreoffice,
                                        expected) -> None:
    used: list[str] = []

    def fake_word(_docx: Path, out: Path) -> Path:
        used.append("word")
        if word_fails:
            raise doc_converter.DocConversionError("Microsoft Word did not finish in time")
        return out

    def fake_libreoffice(_docx: Path, out: Path, _soffice: Path) -> Path:
        used.append("libreoffice")
        return out

    monkeypatch.setattr(doc_converter, "find_word",
                        lambda: tmp_path / "WINWORD.EXE" if word else None)
    monkeypatch.setattr(doc_converter, "word_bridge_available", lambda: True)
    monkeypatch.setattr(doc_converter, "find_libreoffice",
                        lambda: tmp_path / "soffice.exe" if libreoffice else None)
    monkeypatch.setattr(doc_converter, "convert_with_word", fake_word)
    monkeypatch.setattr(doc_converter, "convert_with_libreoffice", fake_libreoffice)
    assert doc_converter.available()
    try:
        doc_converter.convert_docx_to_doc(tmp_path / "x.docx", tmp_path / "x.doc")
    except doc_converter.DocConversionError:
        used.append("error")
    assert used == expected


@pytest.mark.parametrize(("command", "expected"), [
    ('"C:\\Program Files\\Microsoft Office\\root\\Office16\\WINWORD.EXE" /Automation',
     "C:\\Program Files\\Microsoft Office\\root\\Office16\\WINWORD.EXE"),
    ("C:\\Program Files\\Microsoft Office\\Root\\Office16\\WINWORD.EXE /Automation",
     "C:\\Program Files\\Microsoft Office\\Root\\Office16\\WINWORD.EXE"),
    ("C:\\PROGRA~1\\MICROS~1\\Office14\\WINWORD.EXE /automation",
     "C:\\PROGRA~1\\MICROS~1\\Office14\\WINWORD.EXE"),
    ("", None),
])
def test_word_path_from_registry_command(command, expected) -> None:
    exe = doc_converter._command_exe(command)
    assert (str(exe) if exe else None) == expected


@pytest.mark.parametrize(("script", "timeout", "problem"), [
    ("import sys; sys.exit(11)", 60, "could not open the .docx"),
    ("import sys; sys.exit(0)", 60, "did not save the .doc"),  # no file made
    ("import time; time.sleep(30)", 1, "did not finish in time"),
])
def test_word_helper_problems_become_conversion_errors(tmp_path, monkeypatch, script, timeout,
                                                       problem) -> None:
    monkeypatch.setattr(doc_converter, "_helper_command",
                        lambda _src, _out: ([sys.executable, "-c", script], None))
    docx = tmp_path / "x.docx"
    docx.write_bytes(b"PK")
    with pytest.raises(doc_converter.DocConversionError, match=problem):
        doc_converter.convert_with_word(docx, tmp_path / "x.doc", timeout=timeout)
    assert not (tmp_path / "x.doc").exists()


@pytest.mark.slow
@pytest.mark.skipif(not doc_converter.word_available(), reason="Microsoft Word not installed")
def test_doc_conversion_with_word(tmp_path, document, meta) -> None:
    docx = export_docx(document, tmp_path / "x.docx", meta, template=TEMPLATE)
    out = doc_converter.convert_with_word(docx, tmp_path / "x.doc")
    data = out.read_bytes()
    assert data[:8] == OLE2_HEADER
    assert b"CERTIFICATION" in data or "CERTIFICATION".encode("utf-16-le") in data
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.doc", "x.docx"]  # no lock files


@pytest.mark.skipif(not doc_converter.libreoffice_available(), reason="LibreOffice not installed")
def test_doc_conversion_with_libreoffice(tmp_path, document, meta) -> None:
    docx = export_docx(document, tmp_path / "x.docx", meta, template=TEMPLATE)
    out = doc_converter.convert_with_libreoffice(docx, tmp_path / "x.doc")
    assert out.read_bytes()[:8] == OLE2_HEADER
