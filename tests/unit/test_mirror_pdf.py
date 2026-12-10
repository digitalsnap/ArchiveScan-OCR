"""The mirror copy as a PDF: the page picture, each line real text where it was printed."""

from __future__ import annotations

import ctypes
import io
import re
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as raw
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.engine import fontfit
from app.engine.exporters import ttf
from app.engine.exporters.docx_exporter import DocxMetadata
from app.engine.exporters.mirror_pdf import MirrorPdf, export_mirror_pdf
from app.engine.mirror import MirrorLine, MirrorPage, MirrorRun

pytestmark = pytest.mark.skipif(not {"Arial", "Times New Roman", "Segoe UI"}
                                <= set(fontfit.installed()),
                                reason="the standard Windows fonts are not installed")
NOTE = "Made by a test. The scanned original remains the official copy."


def _page(width: float = 612.0, height: float = 792.0, grey: bool = False) -> MirrorPage:
    picture = np.full((round(height), round(width), 3), 250, np.uint8)
    if not grey:
        picture[:80, :, 2] = 170  # a blue band
    lines = [
        MirrorLine([MirrorRun("Amount to Pay")],
                   fontfit.Fit("Arial", False, 10.0, 388.0, 140.0, 66.0, -0.1), "232323"),
        MirrorLine([MirrorRun("Php "), MirrorRun("1,25O.00", weak=True)],
                   fontfit.Fit("Arial", True, 16.0, 388.0, 162.0, 100.0, 0.2, 95), "232323"),
        MirrorLine([MirrorRun("Total", ai_from="Tota1")],
                   fontfit.Fit("Times New Roman", False, 8.0, 292.0, 387.0, 18.0, 0.0),
                   "FFFFFF"),
        MirrorLine([MirrorRun("Señor, CO₂ levels")],
                   fontfit.Fit("Arial", False, 9.0, 60.0, 600.0, 80.0, 0.0), "000000"),
    ]
    return MirrorPage(width, height, picture, width, height, lines)


def _export(tmp_path: Path, pages: list[MirrorPage], approved: bool = False) -> Path:
    return export_mirror_pdf(pages, tmp_path / "mirror.pdf", DocxMetadata(title="Bill"),
                             highlight_weak=not approved, note=NOTE)


class _Chars:
    """What a PDF reader finds about each letter of a page."""

    def __init__(self, page: pdfium.PdfPage) -> None:
        self.page = page
        self.textpage = page.get_textpage()
        self.text = self.textpage.get_text_range()

    def at(self, text: str, offset: int = 0) -> int:
        return self.text.index(text) + offset

    def origin(self, index: int) -> tuple[float, float]:
        x, y = ctypes.c_double(), ctypes.c_double()
        raw.FPDFText_GetCharOrigin(self.textpage.raw, index, x, y)
        return x.value, y.value

    def size(self, index: int) -> float:
        return raw.FPDFText_GetFontSize(self.textpage.raw, index)

    def colour(self, index: int) -> tuple[int, int, int]:
        r, g, b, a = (ctypes.c_ulong() for _ in range(4))
        raw.FPDFText_GetFillColor(self.textpage.raw, index, r, g, b, a)
        return r.value, g.value, b.value

    def font(self, index: int) -> tuple[str, bool]:
        """The letter's font name and whether the font is in the file."""
        font = raw.FPDFTextObj_GetFont(raw.FPDFText_GetTextObject(self.textpage.raw, index))
        buffer = ctypes.create_string_buffer(256)
        raw.FPDFFont_GetBaseFontName(font, buffer, 256)
        return buffer.value.decode("latin-1"), bool(raw.FPDFFont_GetIsEmbedded(font))


def test_each_page_has_its_paper_and_its_picture_from_the_top_left(tmp_path: Path) -> None:
    path = _export(tmp_path, [_page(), _page(792.0, 612.0, grey=True)])
    pdf = pdfium.PdfDocument(str(path))
    assert [tuple(page.get_size()) for page in pdf] == [(612.0, 792.0), (792.0, 612.0)]
    filters = [[obj.get_filters() for obj in page.get_objects()
                if obj.type == raw.FPDF_PAGEOBJ_IMAGE] for page in pdf]
    assert filters == [[["DCTDecode"]], [["FlateDecode"]]]  # colour as JPEG, grey lossless
    shown = np.asarray(pdf[0].render(scale=1).to_pil().convert("RGB")).astype(int)
    assert np.abs(shown[40, 30] - (250, 250, 170)).max() <= 4   # the band at the top ...
    assert np.abs(shown[700, 30] - (250, 250, 250)).max() <= 4  # ... the paper below it
    assert pdf.get_metadata_dict()["Title"] == "Bill"


def test_each_line_is_text_on_its_printed_baseline_in_its_font(tmp_path: Path) -> None:
    chars = _Chars(pdfium.PdfDocument(str(_export(tmp_path, [_page()])))[0])
    for start, fit, colour in (("Amount", (388.0, 140.0, 10.0), (35, 35, 35)),
                               ("Php", (388.0, 162.0, 16.0), (35, 35, 35)),
                               ("Total", (292.0, 387.0, 8.0), (255, 255, 255))):
        index = chars.at(start)
        x, y = chars.origin(index)
        assert x == pytest.approx(fit[0], abs=0.01) and y == pytest.approx(792 - fit[1], abs=0.01)
        assert chars.size(index) == pytest.approx(fit[2], abs=0.01)
        assert chars.colour(index) == colour
    names = {chars.font(chars.at(start)) for start in ("Amount", "Php", "Total")}
    assert {name.split("+", 1)[1] for name, _ in names} == {"ArialMT", "Arial-BoldMT",
                                                           "TimesNewRomanPSMT"}
    assert all(embedded and "+" in name for name, embedded in names)  # cut down, in the file


def test_letters_follow_the_fitted_spacing_and_stretch(tmp_path: Path) -> None:
    chars = _Chars(pdfium.PdfDocument(str(_export(tmp_path, [_page()])))[0])
    face = ttf.load(fontfit.FONT_DIR / "arialbd.ttf")
    index = chars.at("Php")
    step = chars.origin(index + 1)[0] - chars.origin(index)[0]
    width = round(face.width(face.glyph("P"))) / 1000  # widths are whole thousandths
    assert step == pytest.approx(width * 16 * 0.95 + 0.2, abs=0.002)
    plain = ttf.load(fontfit.FONT_DIR / "arial.ttf")
    index = chars.at("Amount")
    step = chars.origin(index + 1)[0] - chars.origin(index)[0]
    width = round(plain.width(plain.glyph("A"))) / 1000
    assert step == pytest.approx(width * 10 - 0.1, abs=0.002)


def test_text_is_copied_as_typed_and_missing_letters_come_from_another_font(
        tmp_path: Path) -> None:
    chars = _Chars(pdfium.PdfDocument(str(_export(tmp_path, [_page()])))[0])
    for line in ("Amount to Pay", "Php 1,25O.00", "Total", "Señor, CO₂ levels", NOTE):
        assert line in chars.text  # plain spaces, not no-break spaces
    assert "\xa0" not in chars.text
    arial, _ = chars.font(chars.at("CO₂", 1))
    subscript, embedded = chars.font(chars.at("CO₂", 2))  # Arial has no subscript two
    assert arial.endswith("+ArialMT") and subscript.endswith("+SegoeUI") and embedded


@pytest.mark.parametrize("approved", [False, True])
def test_review_marks_show_until_approval(tmp_path: Path, approved: bool) -> None:
    pdf = pdfium.PdfDocument(str(_export(tmp_path, [_page()], approved)))
    shown = np.asarray(pdf[0].render(scale=2).to_pil().convert("RGB")).astype(int)
    yellow = ((shown[..., 0] > 240) & (shown[..., 1] > 240) & (shown[..., 2] < 40)).sum()
    shaded = (np.abs(shown - (0xDD, 0xCF, 0xF4)).max(axis=2) <= 3).sum()  # AI change mark
    if approved:
        assert yellow == 0 and shaded == 0
    else:
        assert yellow > 500 and shaded > 100


def test_the_footer_note_is_at_the_bottom_edge(tmp_path: Path) -> None:
    chars = _Chars(pdfium.PdfDocument(str(_export(tmp_path, [_page(), _page()])))[1])
    index = chars.at(NOTE)
    x, y = chars.origin(index)
    assert 0 < y < 12 and 0 < x < 306  # centred along the bottom
    assert chars.size(index) == pytest.approx(6.0)


def test_the_file_is_well_formed_and_small(tmp_path: Path) -> None:
    path = _export(tmp_path, [_page(), _page(grey=True)])
    data = path.read_bytes()
    xref = int(re.search(rb"startxref\n(\d+)\n%%EOF\n$", data).group(1))
    assert data[xref:xref + 4] == b"xref"
    table = data[xref:].split(b"trailer")[0].split(b"\n")
    count = int(table[1].split()[1])
    offsets = [int(row[:10]) for row in table[3:3 + count - 1]]
    for number, offset in enumerate(offsets, start=1):
        assert data[offset:].startswith(f"{number} 0 obj\n".encode())
    assert len(data) < 120_000  # fonts cut down to their letters, not whole files


def test_pages_pass_through_on_their_way_to_the_word_copy(tmp_path: Path) -> None:
    pdf = MirrorPdf(DocxMetadata(), note=NOTE)
    pages = [_page(), _page()]
    assert list(pdf.take(pages)) == pages
    assert len(pdfium.PdfDocument(pdf.to_bytes())) == 2


def _drawn(font: bytes | Path, text: str) -> np.ndarray:
    face = ImageFont.truetype(io.BytesIO(font) if isinstance(font, bytes) else str(font), 64)
    image = Image.new("L", (400, 100), 0)
    ImageDraw.Draw(image).text((10, 10), text, font=face, fill=255)
    return np.asarray(image)


def test_a_cut_down_font_keeps_the_letters_used_and_their_parts() -> None:
    path = fontfit.FONT_DIR / "arial.ttf"
    face = ttf.load(path)
    small = face.subset([face.glyph(ch) for ch in "Señor"])  # ñ is built from n and ~
    assert len(small) < len(face.data) / 10
    assert np.array_equal(_drawn(small, "Señor"), _drawn(path, "Señor"))
    assert _drawn(small, "xyz").max() == 0  # letters not used are empty
    assert face.embeddable and face.name == "ArialMT"
