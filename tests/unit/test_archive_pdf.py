"""The archive copy: PDF/A-3b with the reviewed text behind the page pictures."""

from __future__ import annotations

import hashlib
import re
import zlib
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest
from PIL import Image, ImageDraw

from app.engine import fontfit
from app.engine.document import Block, EditableDocument, Run
from app.engine.exporters.archive_pdf import (
    ArchiveSource,
    Attachment,
    archive_pages,
    burn,
    covered,
    export_archive_pdf,
)
from app.engine.exporters.docx_exporter import DocxMetadata
from app.engine.ocr.base import OcrWord
from app.services.document_service import RecordMetadata
from app.services.errors import OriginalChangedError, ValidationError
from tests.conftest import make_users
from tests.form_photo import font

pytestmark = pytest.mark.skipif("Arial" not in fontfit.installed(),
                                reason="the standard Windows fonts are not installed")
META = DocxMetadata(title="Katibayan ng Kapanganakan", ref_no="AR-2026-001",
                    doc_type="Certificate", author="Records Office", tags=["birth", "2026"])


def _page(tmp_path: Path, texts=("Republika", "ng", "Pilipinas", "Señor", "₱1,250.00"),
          colour: bool = True) -> tuple[Path, list[OcrWord]]:
    img = Image.new("RGB" if colour else "L", (2550, 3300), "white")
    draw = ImageDraw.Draw(img)
    face = font(50)
    words, x = [], 200
    for i, text in enumerate(texts):
        left, top, right, bottom = draw.textbbox((x, 300), text, font=face)
        draw.text((x, 300), text, fill="black", font=face)
        words.append(OcrWord(text, left, top, right - left, bottom - top, 95, 1, 1, 1, i + 1))
        x = right + 30
    path = tmp_path / ("page.jpg" if colour else "page.png")
    img.save(path, dpi=(300, 300), **({"quality": 90} if colour else {}))
    return path, words


def _document(words: list[OcrWord], **changed: str) -> EditableDocument:
    runs: list[Run] = []
    for i, word in enumerate(words):
        if i:
            runs.append(Run(" "))
        runs.append(Run(changed.get(word.text, word.text), ref=f"0:{i}"))
    return EditableDocument(blocks=[Block(kind="paragraph", runs=runs, page=0)])


def _streams(data: bytes) -> list[bytes]:
    out = []
    for match in re.finditer(rb"<<([^>]*(?:>>[^>]*)?)>>\nstream\n", data):
        start = match.end()
        end = data.index(b"\nendstream", start)
        body = data[start:end]
        if b"/FlateDecode" in match.group(1):
            try:
                body = zlib.decompress(body)
            except zlib.error:
                continue
        out.append(body)
    return out


def _attachments(path: Path) -> list[bytes]:
    pdf = pdfium.PdfDocument(path.read_bytes())
    out = []
    for i in range(pdf.count_attachments()):
        out.append(bytes(pdf.get_attachment(i).get_data()))
    return out


def test_the_text_is_the_reviewed_text_invisible_behind_the_picture(tmp_path) -> None:
    picture, words = _page(tmp_path)
    scan = tmp_path / "01-scan.png"
    Image.open(picture).save(scan)
    digest = hashlib.sha256(scan.read_bytes()).hexdigest()
    out = export_archive_pdf(
        archive_pages([ArchiveSource(words, picture)], _document(words, Pilipinas="Pilipinas!")),
        tmp_path / "a.pdf", META, attachments=[Attachment(scan, scan.name, digest)])

    data = out.read_bytes()
    pdf = pdfium.PdfDocument(data)
    assert tuple(pdf[0].get_size()) == (612.0, 792.0)  # 2550 x 3300 at 300 dpi
    text = pdf[0].get_textpage()
    assert text.get_text_range() == "Republika ng Pilipinas! Señor ₱1,250.00"
    # each word where it was read (pdfium: points from the bottom left)
    left, _bottom, _right, top = text.get_charbox(0)
    assert abs(left - words[0].left * 72 / 300) < 1.5
    assert abs((792 - top) - words[0].top * 72 / 300) < 3
    # invisible, and drawn over nothing else: the page shows only the picture
    contents = [s for s in _streams(data) if b" Tj" in s]
    assert contents and all(b"BT 3 Tr" in s for s in contents)
    for page_stream in contents:  # never the empty glyph
        for hexed in re.findall(rb"<([0-9A-F]+)> Tj", page_stream):
            assert all(hexed[i:i + 4] != b"0000" for i in range(0, len(hexed), 4))
    assert picture.read_bytes() in data  # the JPEG exactly as stored
    assert _attachments(out) == [scan.read_bytes()]  # the scan, untouched
    described = f"SHA-256 {digest}".encode("utf-16-be").hex().upper().encode()
    assert described in data  # the fingerprint in the attachment's description


def test_a_grey_picture_is_packed_without_loss(tmp_path) -> None:
    picture, words = _page(tmp_path, colour=False)
    out = export_archive_pdf(archive_pages([ArchiveSource(words, picture)], _document(words)),
                             tmp_path / "g.pdf", META, part=2)
    pdf = pdfium.PdfDocument(out.read_bytes())
    image = next(obj for obj in pdf[0].get_objects()
                 if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE)
    shown = image.get_bitmap().to_pil().convert("L")
    assert np.array_equal(np.asarray(shown), np.asarray(Image.open(picture).convert("L")))
    assert pdf.count_attachments() == 0


def test_redaction_boxes_are_burned_in_and_their_words_left_out(tmp_path) -> None:
    picture, words = _page(tmp_path)
    secret = words[3]
    box = (secret.left - 5, secret.top - 5, secret.width + 10, secret.height + 10)
    assert covered(secret, [box]) and not covered(words[2], [box])
    out = export_archive_pdf(
        archive_pages([ArchiveSource(words, picture, redact=[box])], _document(words),
                      typed=False), tmp_path / "r.pdf", META, part=2)
    data = out.read_bytes()
    pdf = pdfium.PdfDocument(data)
    assert "Señor" not in pdf[0].get_textpage().get_text_range()
    assert picture.read_bytes() not in data  # the picture was packed again
    shown = pdf[0].render(scale=300 / 72).to_pil().convert("L")
    left, top = secret.left + 2, secret.top + 2
    inside = shown.crop((left, top, left + secret.width - 4, top + secret.height - 4))
    assert np.asarray(inside).max() < 40  # black, whatever was printed there
    grey = np.asarray(Image.open(picture).convert("L"))
    burned = burn(grey, [box])
    assert burned[box[1] + 1, box[0] + 1] == 0 and grey.max() == 255 == burned.max()


def test_the_files_pass_as_pdfa(tmp_path, verapdf) -> None:
    picture, words = _page(tmp_path)
    scan = tmp_path / "01-scan.png"
    Image.open(picture).save(scan)
    digest = hashlib.sha256(scan.read_bytes()).hexdigest()
    archive = export_archive_pdf(archive_pages([ArchiveSource(words, picture)],
                                               _document(words)), tmp_path / "a.pdf", META,
                                 attachments=[Attachment(scan, scan.name, digest)])
    assert verapdf(archive, "3b").startswith("PASS")
    grey, grey_words = _page(tmp_path, colour=False)
    redacted = export_archive_pdf(
        archive_pages([ArchiveSource(grey_words, grey, redact=[(10, 10, 300, 300)])],
                      _document(grey_words), typed=False), tmp_path / "r.pdf", META, part=2)
    assert verapdf(redacted, "2b").startswith("PASS")


def test_an_attachment_must_match_its_fingerprint(tmp_path) -> None:
    picture, words = _page(tmp_path)
    with pytest.raises(ValueError):
        export_archive_pdf(archive_pages([ArchiveSource(words, picture)], _document(words)),
                           tmp_path / "a.pdf", META,
                           attachments=[Attachment(picture, "x.jpg", "0" * 64)])


def _scan(tmp_path: Path) -> Path:
    from tests.fakes import FAKE_TEXT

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


def test_an_approved_record_exports_its_archive_pdf(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, reviewer = make_users(services)
    source = _scan(tmp_path)
    record = services.documents.import_record(encoder, [source], RecordMetadata(
        ref_no="AR-2026-002"))
    services.processing.process_record(record.id)
    with pytest.raises(ValidationError) as early:
        services.exports.export(encoder, record.id, ("docx", "pdfa"))
    assert early.value.code == "pdfa_needs_approval"

    services.documents.submit_for_review(encoder, record.id)
    services.documents.approve(reviewer, record.id)
    result = services.exports.export(reviewer, record.id, ("docx", "pdfa"))
    assert result.files["pdfa"].name == "AR-2026-002-archive.pdf"
    pdf = pdfium.PdfDocument(result.files["pdfa"].read_bytes())
    assert "Republic of the Philippines" in pdf[0].get_textpage().get_text_range()
    assert _attachments(result.files["pdfa"]) == [source.read_bytes()]
    manifest = result.manifest.read_text(encoding="utf-8")
    assert "output/AR-2026-002-archive.pdf" in manifest

    original = services.documents.abs_path(services.documents.pages(record.id)[0].source_file)
    original.chmod(0o666)
    original.write_bytes(b"changed")
    with pytest.raises(OriginalChangedError):
        services.exports.export(reviewer, record.id, ("docx", "pdfa"))
