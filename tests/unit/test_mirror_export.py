"""Exporting a record as a mirror copy: the export service, its audit and manifest."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pytest
from docx import Document
from docx.oxml.ns import qn
from PIL import Image, ImageDraw

from app.engine import fontfit
from app.services.audit import list_audit
from app.services.document_service import RecordMetadata
from app.services.errors import NotFoundError, ValidationError
from tests.bill_page import write_bill_pdf
from tests.conftest import make_users
from tests.fakes import FAKE_TEXT
from tests.form_photo import font

pytestmark = pytest.mark.skipif("Arial" not in fontfit.installed(),
                                reason="the standard Windows fonts are not installed")
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"


def _scan(tmp_path: Path) -> Path:
    """A page with the fake engine's words printed where it reports them."""
    page = Image.new("RGB", (2550, 3300), "white")
    draw = ImageDraw.Draw(page)
    face = font(34)
    x = 100
    for text, _ in FAKE_TEXT:
        draw.text((x, 104), text, font=face, fill=(30, 30, 30))
        x += 30 * len(text) + 20
    path = tmp_path / "scanner-output" / "letter.png"
    path.parent.mkdir(exist_ok=True)
    page.save(path, dpi=(300, 300))
    return path


def _boxes(path: Path) -> list[str]:
    doc = Document(str(path))
    return ["".join(t.text for t in anchor.iter(qn("w:t")))
            for anchor in doc.element.body.iter(f"{WP}anchor")
            if anchor.find(f"{WP}docPr").get("name").startswith("Line ")]


def test_a_mirror_export_lays_the_text_over_the_page_picture(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, reviewer = make_users(services)
    record = services.documents.import_record(encoder, [_scan(tmp_path)], RecordMetadata(
        ref_no="LTR-2024-001"))
    services.processing.process_record(record.id)
    assert services.exports.can_mirror(record.id)

    result = services.exports.export(encoder, record.id, ("docx", "txt"), layout="mirror")
    doc = Document(str(result.files["docx"]))
    assert len(doc.sections) == 1 and doc.sections[0].left_margin == 0
    pictures = [a for a in doc.element.body.iter(f"{WP}anchor") if a.get("behindDoc") == "1"]
    assert len(pictures) == 1
    boxes = _boxes(result.files["docx"])
    assert "Republic of the Philippines" in boxes
    assert "Katibayan" not in " ".join(boxes)  # read unsurely: left in the picture
    assert "Katibayan" in result.files["txt"].read_text(encoding="utf-8")  # text unchanged

    audit = [e for e in list_audit(services.db) if e.action == "export"]
    assert audit[-1].details["layout"] == "mirror"
    assert json.loads(result.manifest.read_text(encoding="utf-8"))["layout"] == "mirror"

    services.documents.submit_for_review(encoder, record.id)
    services.documents.approve(reviewer, record.id)
    flowing = services.exports.export(reviewer, record.id, ("docx",))
    assert not [a for a in Document(str(flowing.files["docx"])).element.body.iter(
        f"{WP}anchor") if a.get("behindDoc") == "1"]  # the flowing copy as before
    assert json.loads(flowing.manifest.read_text(encoding="utf-8"))["layout"] == "flowing"


def test_a_mirror_copy_is_also_written_as_a_pdf(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    record = services.documents.import_record(encoder, [_scan(tmp_path)], RecordMetadata(
        ref_no="LTR-2024-002"))
    services.processing.process_record(record.id)

    result = services.exports.export(encoder, record.id, ("docx", "pdf"), layout="mirror")
    assert sorted(result.files) == ["docx", "pdf"]
    assert result.files["pdf"].name == "LTR-2024-002.pdf"
    pdf = pdfium.PdfDocument(result.files["pdf"].read_bytes())  # the file stays free
    assert len(pdf) == 1 and tuple(pdf[0].get_size()) == (612.0, 792.0)
    text = pdf[0].get_textpage().get_text_range()
    assert "Republic of the Philippines" in text  # the same lines as the Word file
    assert "Republic of the Philippines" in _boxes(result.files["docx"])
    assert "Katibayan" not in text  # read unsurely: left in the picture, as in Word
    assert "official copy" in text  # the footer note
    audit = [e for e in list_audit(services.db) if e.action == "export"]
    assert audit[-1].details["formats"] == ["docx", "pdf"]
    manifest = json.loads(result.manifest.read_text(encoding="utf-8"))
    assert "output/LTR-2024-002.pdf" in {entry["path"] for entry in manifest["files"]}

    alone = services.exports.export(encoder, record.id, ("pdf",), layout="mirror")
    assert sorted(alone.files) == ["pdf"]
    with pytest.raises(ValidationError) as refused:
        services.exports.export(encoder, record.id, ("docx", "pdf"))  # flowing text
    assert refused.value.code == "pdf_needs_mirror"


def test_a_pdf_with_its_own_text_is_mirrored_from_the_file(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    source = write_bill_pdf(tmp_path / "bill.pdf")
    record = services.documents.import_record(encoder, [source], RecordMetadata())
    services.processing.process_record(record.id)
    content = services.documents.current_version(record.id).content
    tables = [b for b in content.blocks if b.kind == "table"]
    for table in tables:  # as a record read before 0.8.0 stored them
        table.cell_refs = []
    services.documents.save_draft(encoder, record.id, content, base_version_no=1)

    result = services.exports.export(encoder, record.id, ("docx",), layout="mirror")
    boxes = _boxes(result.files["docx"])
    for line in ("Statement Summary", "Ms. Maria Santos Reyes", "Php 1,250.00",
                 "Account Number", "Thank you for your payment."):
        assert line in boxes


def test_a_mirror_copy_needs_the_page_pictures(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    record = services.documents.import_record(encoder, [_scan(tmp_path)], RecordMetadata())
    services.processing.process_record(record.id)
    with pytest.raises(ValidationError):
        services.exports.export(encoder, record.id, ("docx",), layout="poster")
    page = services.documents.pages(record.id)[0]
    shown = services.documents.abs_path(page.display_path)
    shutil.move(shown, tmp_path / "moved-away.jpg")
    assert not services.exports.can_mirror(record.id)
    with pytest.raises(ValidationError):
        services.exports.export(encoder, record.id, ("docx",), layout="mirror")
    assert services.exports.export(encoder, record.id, ("docx",)).files["docx"].is_file()


def test_review_shows_a_page_of_the_mirror_copy_without_writing_it(fake_services,
                                                                    tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    record = services.documents.import_record(encoder, [_scan(tmp_path)], RecordMetadata(
        ref_no="LTR-2024-002"))
    services.processing.process_record(record.id)
    page = services.documents.pages(record.id)[0]
    word = next(w for w in services.documents.latest_ocr(page.id).words
                if w.text == "Philippines")
    saved = services.documents.current_version(record.id).content

    picture = services.exports.mirror_preview(record.id, 0, saved)
    with Image.open(services.documents.abs_path(page.display_path)) as shown:
        assert picture.shape == (shown.height, shown.width, 3)  # the words read sit on it

    def spot(image: np.ndarray) -> np.ndarray:
        return image[word.top:word.top + word.height, word.left:word.left + word.width]

    assert (spot(picture) < 128).any()  # the word is drawn where it was read
    edited = copy.deepcopy(saved)       # a change not saved yet shows in the mirror
    run = next(r for b in edited.blocks for r in b.runs if "Philippines" in r.text)
    run.text = run.text.replace("Philippines", "Pilipinas")
    assert not np.array_equal(spot(services.exports.mirror_preview(record.id, 0, edited)),
                              spot(picture))
    assert not services.exports.output_dir(record).exists()  # nothing written, no export
    assert not [e for e in list_audit(services.db) if e.action == "export"]
    with pytest.raises(NotFoundError):
        services.exports.mirror_preview(record.id, 3, saved)
    shutil.move(services.documents.abs_path(page.display_path), tmp_path / "away.png")
    with pytest.raises(ValidationError) as missing:
        services.exports.mirror_preview(record.id, 0, saved)
    assert missing.value.code == "mirror_unavailable"
