"""Redacted copies: what is found, what is blacked out, and that nothing leaks."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import ClassVar

import numpy as np
import pypdfium2 as pdfium
import pytest
from docx import Document
from PIL import Image, ImageDraw

from app.engine import fontfit
from app.engine.document import Block, EditableDocument, Picture, Run
from app.engine.ocr.base import OcrWord
from app.engine.redact import BAR, box_of, find_in_text, redact_document, term_patterns
from app.services.audit import list_audit
from app.services.document_service import RecordMetadata
from app.services.errors import InvalidStateError, ValidationError
from app.services.page_service import PageEdit
from app.services.redaction_service import Mark
from app.services.settings_service import AppSettings
from tests.conftest import make_users
from tests.fakes import FakeEngine
from tests.form_photo import font


def _labels(text: str, terms=(), **kw) -> list[tuple[str, str]]:
    return [(text[s:e], label) for s, e, label in find_in_text(text, term_patterns(terms), **kw)]


@pytest.mark.parametrize(("text", "found"), [
    ("TIN: 123-456-789-000", [("123-456-789-000", "tin")]),
    ("TIN 123 456 789", [("123 456 789", "tin")]),
    ("PhilSys No. 1234-5678-9012-3456", [("1234-5678-9012-3456", "philsys")]),
    ("SSS No. 34-1234567-8", [("34-1234567-8", "sss")]),
    ("UMID CRN 0111-1234567-8", [("0111-1234567-8", "crn")]),
    ("PhilHealth 12-345678901-2", [("12-345678901-2", "philhealth")]),
    ("Pag-IBIG MID 1234-5678-9012", [("1234-5678-9012", "pagibig")]),
    ("License No. N01-12-345678", [("N01-12-345678", "license")]),
    ("Passport P1234567A", [("P1234567A", "passport")]),
    ("Passport EB1234567", [("EB1234567", "passport")]),
    ("Cel. 0917 123 4567", [("0917 123 4567", "phone")]),
    ("Tel. +63 917-123-4567", [("+63 917-123-4567", "phone")]),
    ("Tel. (02) 8123-4567", [("(02) 8123-4567", "phone")]),
    ("e-mail: juana.santos@example.gov.ph", [("juana.santos@example.gov.ph", "email")]),
    ("Account 12345678901234", [("12345678901234", "number")]),
])
def test_numbers_and_addresses_are_found(text: str, found: list) -> None:
    assert _labels(text) == found


def test_dates_only_on_lines_about_birth() -> None:
    assert _labels("Date of birth: 5 March 1990") == [("5 March 1990", "birth_date")]
    assert _labels("Petsa ng kapanganakan: Marso 5, 1990") == [("Marso 5, 1990", "birth_date")]
    assert _labels("DOB 1990-03-05") == [("1990-03-05", "birth_date")]
    assert _labels("Issued on 5 March 2026") == []


@pytest.mark.parametrize("text", ["Ordinance No. 12-2026, Page 3", "Series of 2026",
                                  "Lot 15 Block 7, Phase 2", "Total: 1,250.00",
                                  "Resolution 2026-045"])
def test_ordinary_numbers_are_left_alone(text: str) -> None:
    assert _labels(text) == []


def test_names_from_the_list_whole_words_any_case_or_accent() -> None:
    terms = ["Juana Santos", "Peña"]
    assert _labels("Name: JUANA  SANTOS", terms) == [("JUANA  SANTOS", "list")]
    assert _labels("Witness: Jose Pena", terms) == [("Pena", "list")]
    assert _labels("Juanita Santosa", terms) == []


def _word(text: str, n: int, line: int = 1) -> OcrWord:
    return OcrWord(text, 100 * n, 100 * line, 80, 30, 95, 1, 1, line, n)


def test_the_text_is_blacked_out_word_by_word() -> None:
    words = {0: [_word("Name:", 0), _word("Juana", 1), _word("Santos", 2), _word("ok", 3)]}
    runs = [Run("Name:", ref="0:0"), Run(" "), Run("Jua", ref="0:1"), Run("na", ref="0:1"),
            Run(" "), Run("Santos", ref="0:2"), Run(" "), Run("ok", ref="0:3"),
            Run(" call 0917 123 4567")]
    document = EditableDocument(blocks=[
        Block(kind="paragraph", runs=runs, page=0),
        Block(kind="paragraph", runs=[Run("Typed: TIN 123-456-789")], page=0),
        Block(kind="picture", page=0, pictures=[Picture("processed/x.png", 10, 10)]),
        Block(kind="table", page=0, rows=[["Name: Juana Santos", "ok"]],
              cell_refs=[[["0:0", "0:1", "0:2"], ["0:3"]]])])
    redacted, count = redact_document(document, {"0:1", "0:2"}, words)
    first = "".join(r.text for r in redacted.blocks[0].runs)
    assert first == f"Name: {BAR} {BAR} ok call {BAR}"
    assert "".join(r.text for r in redacted.blocks[1].runs) == f"Typed: TIN {BAR}"
    assert [b.kind for b in redacted.blocks] == ["paragraph", "paragraph", "table"]
    assert redacted.blocks[2].rows == [[f"Name: {BAR} {BAR}", "ok"]]
    assert count == 6
    assert "Juana" not in redacted.plain_text() and "0917" not in redacted.plain_text()


def test_a_changed_cell_is_blacked_out_where_it_changed() -> None:
    words = {0: [_word("Juana", 0), _word("Santos", 1), _word("ok", 2)]}
    document = EditableDocument(blocks=[Block(kind="table", page=0,
                                              rows=[["(see list) ok"], ["typed only"]],
                                              cell_refs=[[["0:0", "0:1", "0:2"]], [[]]])])
    redacted, _ = redact_document(document, {"0:0"}, words)
    # the stretch written over a marked word goes whole, the rest stays
    assert redacted.blocks[0].rows == [[f"{BAR} {BAR} ok"], ["typed only"]]
    emptied = EditableDocument(blocks=[Block(kind="table", page=0, rows=[[""]],
                                             cell_refs=[[["0:0"]]])])
    assert redact_document(emptied, {"0:0"}, words)[0].blocks[0].rows == [[BAR]]


# --------------------------------------------------------------------------- whole copies
LINES = ["Republic of the Philippines", "Name: Juana Santos", "TIN: 123-456-789-000",
         "Mobile: 0917 123 4567", "Date of birth: 5 March 1990", "Issued on 5 March 2026"]
SECRETS = ["Juana", "Santos", "123-456-789", "0917 123 4567", "March 1990",
           "juana@example.com", "0918-765"]


class LinesEngine(FakeEngine):
    """Reads the lines drawn by ``_certificate`` where they were drawn."""

    words: ClassVar[list[OcrWord]] = []

    def recognize(self, image, languages: str, dpi: int | None = None) -> list[OcrWord]:
        self.calls += 1
        return list(self.words)


def _certificate(path: Path, tilt: float = 0.0) -> list[OcrWord]:
    page = Image.new("L", (2550, 3300), 255)
    draw = ImageDraw.Draw(page)
    face = font(44)
    words = []
    for line, text in enumerate(LINES, 1):
        x = 200
        for n, token in enumerate(text.split(), 1):
            left, top, right, bottom = draw.textbbox((x, 200 + line * 140), token, font=face)
            draw.text((x, 200 + line * 140), token, fill=0, font=face)
            words.append(OcrWord(token, left, top, right - left, bottom - top, 95, 1, 1, line,
                                 n))
            x = right + 25
    path.parent.mkdir(parents=True, exist_ok=True)
    if tilt:  # scanned a little crooked
        page = page.rotate(tilt, resample=Image.Resampling.BICUBIC, fillcolor=255)
    page.save(path, dpi=(300, 300))
    return words


@pytest.mark.skipif("Arial" not in fontfit.installed(), reason="Windows fonts not installed")
def test_a_redacted_copy_leaks_nothing(make_services, tmp_path, verapdf) -> None:
    engine = LinesEngine()
    services = make_services(lambda: engine)
    admin, encoder, reviewer = make_users(services)
    settings = services.settings.load()
    services.settings.save(admin, AppSettings(**{
        **settings.__dict__, "redact_terms": ["Juana Santos"], "deskew": False,
        "crop_borders": False, "find_paper": False, "auto_rotate": False}))
    engine.words = _certificate(tmp_path / "in" / "cert.png")
    record = services.documents.import_record(
        encoder, [tmp_path / "in" / "cert.png"],
        RecordMetadata(ref_no="RC-2026-007", title="Birth record of Juana Santos",
                       tags=["Santos"]))
    services.processing.process_record(record.id)
    version = services.documents.current_version(record.id)
    document = version.content
    document.blocks.append(Block(kind="paragraph", page=0, runs=[
        Run("Contact juana@example.com or 0918-765-4321")]))  # typed, no place on the page
    services.documents.save_draft(encoder, record.id, document, version.version_no)

    found = services.redactions.propose(record.id)
    assert sorted(p.mark.label for p in found) == ["birth_date", "list", "phone", "tin"]
    assert {p.text for p in found} >= {"Juana Santos", "123-456-789-000"}
    hand = Mark(found[0].mark.page_id, box_of(engine.words, [0, 1, 2]))  # "Republic of the"
    marks = services.redactions.save(encoder, record.id, [p.mark for p in found] + [hand])
    assert len(marks) == 5 and all(m.uuid for m in marks)
    entry = next(e for e in list_audit(services.db) if e.action == "redaction_change")
    assert entry.details["added"] == 5 and "Juana" not in str(entry.details)

    with pytest.raises(ValidationError) as early:
        services.exports.export_redacted(reviewer, record.id)
    assert early.value.code == "redaction_needs_approval"
    services.documents.submit_for_review(encoder, record.id)
    services.documents.approve(reviewer, record.id)
    result = services.exports.export_redacted(reviewer, record.id)
    pdf_path, docx_path = result.files["redacted_pdf"], result.files["redacted_docx"]
    assert pdf_path.name == "RC-2026-007-redacted.pdf"

    pdf = pdfium.PdfDocument(pdf_path.read_bytes())
    text = pdf[0].get_textpage().get_text_range()
    assert "Issued on 5 March 2026" in text and "Philippines" in text
    meta = str(pdf.get_metadata_dict())
    assert "RC-2026-007 (redacted copy)" in meta
    for secret in [*SECRETS, "Birth record"]:
        assert secret not in text and secret not in meta, secret
    assert pdf.count_attachments() == 0
    shown = np.asarray(pdf[0].render(scale=300 / 72).to_pil().convert("L"))
    name = next(w for w in engine.words if w.text == "Juana")
    assert shown[name.top + 3:name.top + name.height - 3,
                 name.left + 3:name.left + name.width - 3].max() < 40
    assert verapdf(pdf_path, "2b").startswith("PASS")

    with zipfile.ZipFile(docx_path) as package:
        xml = " ".join(package.read(n).decode("utf-8", "replace") for n in package.namelist()
                       if n.endswith((".xml", ".rels")))
    for secret in [*SECRETS, "Birth record"]:
        assert secret not in xml, secret
    body = "\n".join(p.text for p in Document(docx_path).paragraphs)
    assert "Issued on 5 March 2026" in body and BAR in body
    assert "Republic" not in body  # under the box drawn by hand
    assert sum(1 for e in list_audit(services.db) if e.action == "export") == 1


def test_marks_need_a_page_of_the_record(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    page = tmp_path / "p.png"
    image = Image.new("L", (1400, 400), 255)
    ImageDraw.Draw(image).text((40, 40), "scan", fill=0, font=font(40))
    image.save(page, dpi=(300, 300))
    record = services.documents.import_record(encoder, [page], RecordMetadata(ref_no="RC-1"))
    with pytest.raises(InvalidStateError):  # no text yet
        services.redactions.save(encoder, record.id, [])
    services.processing.process_record(record.id)
    with pytest.raises(ValidationError):
        services.redactions.save(encoder, record.id, [Mark(9999, (1, 1, 5, 5))])
    (only,) = services.documents.pages(record.id)
    saved = services.redactions.save(encoder, record.id, [Mark(only.id, (1, 1, 5, 5))])
    assert services.redactions.save(encoder, record.id, []) == []
    assert saved and services.redactions.marks(record.id) == []


@pytest.mark.skipif("Arial" not in fontfit.installed(), reason="Windows fonts not installed")
def test_boxes_on_a_page_read_again_are_checked_before_a_copy(make_services, tmp_path) -> None:
    engine = LinesEngine()
    services = make_services(lambda: engine)
    admin, encoder, reviewer = make_users(services)
    plain = {**services.settings.load().__dict__, "deskew": False, "crop_borders": False,
             "find_paper": False, "auto_rotate": False}
    services.settings.save(admin, AppSettings(**plain))
    engine.words = _certificate(tmp_path / "in" / "cert.png", tilt=1.5)
    record = services.documents.import_record(
        encoder, [tmp_path / "in" / "cert.png"], RecordMetadata(ref_no="RC-2026-008"))
    services.processing.process_record(record.id)
    (page,) = services.documents.pages(record.id)
    name = [i for i, w in enumerate(engine.words) if w.text in ("Juana", "Santos")]
    (mark,) = services.redactions.save(encoder, record.id,
                                       [Mark(page.id, box_of(engine.words, name))])
    assert len(mark.picture) == 64 and services.redactions.stale_pages(record.id) == []

    def read_again() -> None:  # "Read anyway" off and on: the page alone is read again
        for flag in (False, True):
            services.pages.apply(encoder, record.id, [PageEdit(page.uuid, read_anyway=flag)],
                                 reread_ok=True)
        services.processing.process_record(record.id)

    read_again()  # nothing changed: the same picture, the box still covers the name
    assert services.redactions.stale_pages(record.id) == []

    services.settings.save(admin, AppSettings(**{**plain, "deskew": True}))
    read_again()  # now straightened: the picture moved under the box
    assert services.redactions.stale_pages(record.id) == [page.id]
    services.documents.submit_for_review(encoder, record.id)
    services.documents.approve(reviewer, record.id)
    with pytest.raises(ValidationError) as stale:
        services.exports.export_redacted(reviewer, record.id)
    assert stale.value.code == "redaction_marks_stale" and stale.value.params == {"pages": "1"}
    assert not (services.exports.output_dir(record) / "RC-2026-008-redacted.pdf").exists()

    services.redactions.save(encoder, record.id, services.redactions.marks(record.id))
    assert services.redactions.stale_pages(record.id) == [page.id]  # saving is not checking
    services.redactions.save(encoder, record.id, services.redactions.marks(record.id),
                             checked=[page.id])
    assert services.redactions.stale_pages(record.id) == []
    entry = next(e for e in list_audit(services.db) if e.action == "redaction_change")
    assert entry.details["checked_again"] == 1
    assert services.exports.export_redacted(reviewer, record.id).files["redacted_pdf"].is_file()


def test_marks_from_before_pictures_were_kept_are_checked_again(fake_services,
                                                                 tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    page = tmp_path / "p.png"
    image = Image.new("L", (1400, 400), 255)
    ImageDraw.Draw(image).text((40, 40), "scan", fill=0, font=font(40))
    image.save(page, dpi=(300, 300))
    record = services.documents.import_record(encoder, [page], RecordMetadata(ref_no="RC-2"))
    services.processing.process_record(record.id)
    (only,) = services.documents.pages(record.id)
    services.redactions.save(encoder, record.id, [Mark(only.id, (1, 1, 5, 5))])
    with services.db.transaction() as conn:  # a mark saved before 0.9.0 kept the picture
        conn.execute("UPDATE redactions SET picture_sha256 = NULL")
    assert services.redactions.stale_pages(record.id) == [only.id]
