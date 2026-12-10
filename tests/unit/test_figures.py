"""Pictures: detection, cut-outs, layout rows, the document model and Word output."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from PIL import Image

from app.engine.document import Block, EditableDocument, Picture, Run, document_from_layout
from app.engine.exporters.docx_exporter import DocxMetadata, export_docx
from app.engine.figures import (
    Figure,
    crop_figure,
    detect_figures,
    drop_covered_words,
    drop_tall_signs,
    save_picture,
)
from app.engine.layout import FigureBlock, Paragraph, build_page_layout
from app.engine.ocr.base import OcrWord

W, H = 2400, 1800


def _page(colour: bool = False, paper: int | tuple[int, int, int] = 255) -> np.ndarray:
    shape = (H, W, 3) if colour else (H, W)
    page = np.empty(shape, dtype=np.uint8)
    page[...] = paper
    return page


def _word(text: str, x: int, y: int, conf: float = 95.0, line: int = 1, width: int = 0,
          height: int = 40, block: int = 1, par: int = 1) -> OcrWord:
    return OcrWord(text, x, y, width or 26 * len(text), height, conf, block, par, line, 1)


def _ink_words(page: np.ndarray, words: list[OcrWord]) -> list[OcrWord]:
    """Draw a solid bar where each word is, like glyph ink, and return the words."""
    for w in words:
        cv2.rectangle(page, (w.left, w.top + 6), (w.right, w.bottom - 6), 0, -1)
    return words


def _body(page: np.ndarray, top: int = 1300) -> list[OcrWord]:
    return _ink_words(page, [_word("Ito", 220, top), _word("ay", 330, top),
                             _word("nagpapatunay", 420, top), _word("na", 780, top)])


def _seal(page: np.ndarray, centre: tuple[int, int] = (500, 500),
          colour: int | tuple[int, int, int] = 0) -> None:
    cv2.circle(page, centre, 160, colour, 12)
    cv2.circle(page, centre, 70, colour, -1)


# --------------------------------------------------------------------------- detection
def test_seal_is_found_and_its_junk_words_dropped() -> None:
    page = _page()
    _seal(page)
    body = _body(page)
    junk = [_word("@#", 420, 470, conf=22), _word("Sx", 520, 360, conf=35)]
    figures = detect_figures(page, body + junk, (), 300)
    assert len(figures) == 1
    seal = figures[0]
    assert seal.left <= 340 and seal.right >= 660 and seal.top <= 340 and seal.bottom >= 660
    assert drop_covered_words(body + junk, figures) == body


def test_light_coloured_logo_on_cream_paper_is_found_and_cut_clean() -> None:
    page = _page(colour=True, paper=(245, 238, 215))
    _seal(page, colour=(250, 215, 60))  # too light to count as dark ink: found by colour
    figures = detect_figures(page, _body(page), (), 300)
    assert len(figures) == 1
    crop = crop_figure(page, figures[0])
    assert crop[0, 0].tolist() == [255, 255, 255]  # paper turned white
    centre = crop[crop.shape[0] // 2, crop.shape[1] // 2].tolist()
    assert centre == [250, 215, 60]  # the logo keeps its colour


def test_faint_text_is_not_a_picture() -> None:
    page = _page()
    words = _body(page)
    for n in range(4):  # four tightly spaced lines read with low confidence
        top = 400 + n * 58
        words += _ink_words(page, [_word(f"w{n}{k}", 220 + k * 300, top, conf=30, line=n + 2,
                                         width=260, height=52) for k in range(5)])
    assert detect_figures(page, words, (), 300) == []


def test_shaded_box_with_three_readable_lines_is_text_but_one_line_is_a_banner() -> None:
    def shaded(lines: int) -> list[Figure]:
        page = _page()
        cv2.rectangle(page, (300, 300), (1900, 700), 110, -1)
        words = _body(page)
        for n in range(lines):
            words += [_word("MUNICIPALITY", 500, 340 + n * 110, line=n + 2),
                      _word("OFFICE", 900, 340 + n * 110, line=n + 2)]
        return detect_figures(page, words, (), 300)

    assert shaded(3) == []
    assert len(shaded(1)) == 1


def test_ruled_box_around_a_line_of_text_is_text_but_not_around_a_seal_or_digits() -> None:
    def boxed(also: str = "") -> list[Figure]:
        page = _page()
        bottom = 700 if also == "seal" else 420
        cv2.rectangle(page, (300, 300), (1900, bottom), 35, 8)  # a ruled box, not filled
        words = [*_body(page), *_ink_words(page, [_word("Thank", 360, 340, line=2),
                                                  _word("you", 540, 340, line=2)])]
        if also == "seal":
            _seal(page, centre=(1500, 500))
        if also == "walls":  # a row of boxes, its inner walls read surely as |
            for x in (900, 1300):
                cv2.line(page, (x, 300), (x, 420), 35, 8)
                words.append(_word("|", x - 6, 310, conf=94, line=2, width=12, height=100))
        return detect_figures(page, words, (), 300)

    assert boxed() == []
    assert len(boxed("seal")) == 1
    assert len(boxed("walls")) == 1


def test_signs_far_taller_than_the_text_are_a_logo_not_words() -> None:
    body = [_word("Ito", 220, 1300), _word("ay", 330, 1300), _word("nagpapatunay", 420, 1300)]
    logo = _word("@,", 100, 100, conf=90, width=200, height=200)   # a ring logo read as signs
    title = _word("TELCO", 400, 100, conf=90, height=200)          # big letters stay words
    dash = _word("-", 900, 1300, conf=90)
    assert drop_tall_signs([*body, logo, title, dash], 300) == [*body, title, dash]


def test_heading_bar_already_read_as_text_is_not_a_picture() -> None:
    page = _page()
    cv2.rectangle(page, (300, 300), (1300, 420), 40, -1)  # a dark bar with a white heading
    words = [*_body(page), _word("PERSONAL", 340, 335, line=2), _word("DATA", 620, 335, line=2)]
    bar = [(300, 300, 1001, 121)]
    assert len(detect_figures(page, words, (), 300)) == 1  # otherwise a banner
    assert detect_figures(page, words, (), 300, text_boxes=bar) == []
    _seal(page, centre=(1500, 360))  # a seal beside the bar is still a picture
    figures = detect_figures(page, words, (), 300, text_boxes=bar)
    assert len(figures) == 1 and figures[0].left >= 1300 and figures[0].right >= 1650


def test_scanner_edge_band_and_small_marks_are_not_pictures() -> None:
    page = _page()
    page[:, :150] = 30  # dark lid shadow along the whole left edge
    cv2.circle(page, (1200, 900), 20, 0, -1)  # a dot, far below picture size
    assert detect_figures(page, _body(page), (), 300) == []


def test_save_picture_png_for_logos_jpeg_for_large_colour(tmp_path: Path) -> None:
    logo = save_picture(np.full((300, 300), 128, np.uint8), tmp_path / "logo", 300)
    photo = save_picture(np.full((1300, 1300, 3), 90, np.uint8), tmp_path / "photo", 200)
    assert logo.suffix == ".png" and photo.suffix == ".jpg"
    with Image.open(photo) as img:
        assert round(img.info["dpi"][0]) == 200


# --------------------------------------------------------------------------- layout
def _letterhead_words() -> list[OcrWord]:
    header = [("Republika", 950, 1), ("ng", 1220, 1), ("Pilipinas", 1300, 1),
              ("Lalawigan", 850, 2), ("ng", 1110, 2), ("Nueva", 1190, 2), ("Esperanza", 1360, 2),
              ("Bayan", 980, 3), ("ng", 1140, 3), ("San", 1220, 3), ("Isidro", 1320, 3)]
    words = [_word(text, x, 230 + (line - 1) * 60, line=line) for text, x, line in header]
    words += [_word("Ito", 220, 800, block=2, line=1), _word("ay", 330, 800, block=2, line=1),
              _word("totoo.", 420, 800, block=2, line=1)]
    return words


LOGOS = [Figure(220, 210, 330, 330), Figure(1930, 210, 330, 330)]


def test_letterhead_logos_form_a_row_with_the_centred_lines() -> None:
    layout = build_page_layout(_letterhead_words(), 2480, 3000, 0, [], list(reversed(LOGOS)))
    row, body = layout.blocks
    assert isinstance(row, FigureBlock) and isinstance(body, Paragraph)
    assert [f.left for _, f in row.figures] == [220, 1930]  # left to right
    assert len(row.paragraphs) == 1 and row.paragraphs[0].keep_lines


def test_pictures_without_text_beside_them_go_in_by_position() -> None:
    banner = Figure(220, 1000, 2040, 260)
    pair = [Figure(220, 1400, 300, 300), Figure(1900, 1400, 300, 300)]
    layout = build_page_layout(_letterhead_words()[11:], 2480, 3000, 0, [], [banner, *pair])
    kinds = [type(b).__name__ for b in layout.blocks]
    assert kinds == ["Paragraph", "FigureBlock", "FigureBlock"]
    assert len(layout.blocks[2].figures) == 2 and not layout.blocks[2].paragraphs


# --------------------------------------------------------------------------- document model
def _pictures() -> dict[tuple[int, int], Picture]:
    return {(0, 0): Picture("processed/page-001-picture-1.png", 330, 330),
            (0, 1): Picture("processed/page-001-picture-2.png", 330, 330)}


def test_document_row_keeps_text_refs_and_side_pictures() -> None:
    layout = build_page_layout(_letterhead_words(), 2480, 3000, 0, [], LOGOS)
    doc = document_from_layout([layout], 70, _pictures())
    row = doc.blocks[0]
    assert row.kind == "paragraph" and row.centred
    assert [p.align for p in row.pictures] == ["left", "right"]
    assert row.text.splitlines()[0] == "Republika ng Pilipinas"
    assert row.runs[0].ref == "0:0"
    assert doc.blocks[1].text == "Ito ay totoo."
    assert "Republika" in doc.plain_text()

    without = document_from_layout([layout], 70)  # no saved pictures: text is kept
    assert without.blocks[0].pictures == [] and without.blocks[0].text == row.text


def test_lone_pictures_are_aligned_like_on_the_page() -> None:
    small = Figure(220, 1000, 300, 300)
    wide = Figure(220, 1400, 2040, 260)
    layout = build_page_layout([], 2480, 3000, 0, [], [small, wide])
    doc = document_from_layout([layout], 70, _pictures())
    assert [(b.kind, b.pictures[0].align) for b in doc.blocks] == [("picture", "left"),
                                                                   ("picture", "center")]


def test_pictures_survive_json_and_old_documents_still_load() -> None:
    doc = EditableDocument([Block("picture", pictures=[Picture("p/a.png", 10, 20, 200, "right")]),
                            Block("paragraph", [Run("Hi", "0:0")],
                                  pictures=[Picture("p/b.png", 5, 5)])])
    again = EditableDocument.from_json(doc.to_json())
    assert again == doc and len(again.pictures()) == 2
    old = EditableDocument.from_dict({"schema": 1, "blocks": [
        {"kind": "paragraph", "runs": [{"text": "Luma", "ref": None, "weak": False}]}]})
    assert old.blocks[0].pictures == []


def test_picture_files_are_only_read_inside_the_record_folder(tmp_path: Path) -> None:
    (tmp_path / "processed").mkdir()
    (tmp_path / "processed" / "a.png").write_bytes(b"x")
    (tmp_path.parent / "outside.png").write_bytes(b"x")
    assert Picture("processed/a.png", 1, 1).resolve(tmp_path) is not None
    assert Picture("../outside.png", 1, 1).resolve(tmp_path) is None
    assert Picture("processed/missing.png", 1, 1).resolve(tmp_path) is None
    assert Picture("processed/a.png", 1, 1).resolve(None) is None


# --------------------------------------------------------------------------- Word output
@pytest.fixture
def picture_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "record"
    (folder / "processed").mkdir(parents=True)
    for name, colour in (("left", (24, 64, 128)), ("right", (20, 110, 60)),
                         ("banner", (200, 160, 20))):
        size = (600, 80) if name == "banner" else (330, 330)
        Image.new("RGB", size, colour).save(folder / "processed" / f"{name}.png",
                                            dpi=(300, 300))
    return folder


def _picture_document() -> EditableDocument:
    return EditableDocument([
        Block("picture", pictures=[Picture("processed/banner.png", 600, 80, align="right")]),
        Block("paragraph", [Run("Republika ng Pilipinas", "0:0"), Run("\n"),
                            Run("Bayan ng San Isidro", "0:1", weak=True)],
              pictures=[Picture("processed/left.png", 330, 330, align="left"),
                        Picture("processed/right.png", 330, 330, align="right")]),
        Block("paragraph", [Run("Ito ay totoo.")]),
    ])


def test_word_file_has_picture_line_and_borderless_letterhead_row(picture_folder: Path,
                                                                   tmp_path: Path) -> None:
    out = export_docx(_picture_document(), tmp_path / "out.docx", DocxMetadata(),
                      image_root=picture_folder)
    docx = Document(str(out))
    assert len(docx.inline_shapes) == 3
    assert [round(s.width.inches, 2) for s in docx.inline_shapes] == [2.0, 1.1, 1.1]
    assert docx.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    (table,) = docx.tables
    borders = table._tbl.tblPr.find(qn("w:tblBorders"))
    assert {b.get(qn("w:val")) for b in borders} == {"nil"}
    left, middle, right = table.rows[0].cells
    assert middle.text == "Republika ng Pilipinas\nBayan ng San Isidro"
    assert middle.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert any(r.font.highlight_color for r in middle.paragraphs[0].runs)  # weak word
    assert left.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert right.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert "Ito ay totoo." in [p.text for p in docx.paragraphs]


def test_missing_picture_files_leave_the_text(tmp_path: Path) -> None:
    out = export_docx(_picture_document(), tmp_path / "out.docx", DocxMetadata(),
                      image_root=tmp_path / "empty")
    docx = Document(str(out))
    assert len(docx.inline_shapes) == 0 and not docx.tables
    assert "Republika ng Pilipinas\nBayan ng San Isidro" in [p.text for p in docx.paragraphs]
