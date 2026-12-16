"""DocumentEditor: EditableDocument -> rich text -> EditableDocument without losing anything."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCursor

from app.engine.document import Block, EditableDocument, Picture, Run
from app.engine.geometry import PageSetup, Shape
from app.ui.document_editor import BAR_INK, PT_TO_PX, DocumentEditor
from app.ui.theme import PAPER

pytestmark = pytest.mark.ui


def _sample() -> EditableDocument:
    return EditableDocument([
        Block("heading", [Run("REPUBLIC", "0:0"), Run(" "), Run("ACT", "0:1")], level=1),
        Block("paragraph", [Run("Bayan", "0:2"), Run(" "), Run("ng", "0:3"), Run("\n"),
                            Run("Nueva", "0:4"), Run(" "), Run("Esperansa", "0:5", weak=True)]),
        Block("table", rows=[["Name", "Amount"], ["Juan", "1,000"]]),
        Block("page_break", page=1),
        Block("paragraph", [Run("Katibayan", "1:0", weak=True), Run(" "), Run("ito", "1:1")],
              page=1),
    ])


OCR_TEXT = {"0:0": "REPUBLIC", "0:1": "ACT", "0:2": "Bayan", "0:3": "ng", "0:4": "Nueva",
            "0:5": "Esperansa", "1:0": "Katibayan", "1:1": "ito"}


@pytest.fixture
def editor(qtbot) -> DocumentEditor:
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    widget.load(_sample(), OCR_TEXT)
    return widget


def test_round_trip_keeps_structure_refs_and_weak_flags(editor) -> None:
    doc = editor.to_document()
    assert [b.kind for b in doc.blocks] == ["heading", "paragraph", "table", "page_break",
                                            "paragraph"]
    assert doc.blocks[0].level == 1
    assert doc.blocks[1].text == "Bayan ng\nNueva Esperansa"
    assert doc.blocks[2].rows == [["Name", "Amount"], ["Juan", "1,000"]]
    assert doc.blocks[4].page == 1
    assert doc.plain_text() == _sample().plain_text()
    weak = [(r.text, r.ref) for b in doc.blocks for r in b.runs if r.weak]
    assert weak == [("Esperansa", "0:5"), ("Katibayan", "1:0")]
    assert not editor.is_dirty()


def test_correcting_a_weak_word_clears_its_flag(editor) -> None:
    assert editor.select_ref("0:5")
    editor.textCursor().insertText("Esperanza")
    assert editor.is_dirty()
    assert editor.weak_count() == 1
    doc = editor.to_document()
    run = next(r for b in doc.blocks for r in b.runs if r.ref == "0:5")
    assert (run.text, run.weak) == ("Esperanza", False)


def test_next_weak_and_mark_checked(editor) -> None:
    editor.moveCursor(QTextCursor.MoveOperation.Start)
    assert editor.next_weak()
    assert editor.textCursor().selectedText() == "Esperansa"
    assert editor.mark_checked() == 1
    assert editor.weak_refs() == {"1:0"}
    assert editor.next_weak()
    assert editor.textCursor().selectedText() == "Katibayan"
    assert editor.mark_checked() == 1
    assert not editor.next_weak()
    assert editor.to_document().weak_count() == 0


def test_cursor_on_word_reports_its_ref(editor, qtbot) -> None:
    with qtbot.waitSignal(editor.word_activated, timeout=1000) as signal:
        assert editor.find("ito")
    assert signal.args == ["1:1"]
    with qtbot.assertNotEmitted(editor.word_activated):
        editor.select_ref("0:2")  # selections made for the scan view do not echo back


def test_enter_after_heading_starts_plain_paragraph(editor, qtbot) -> None:
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.Start)
    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
    editor.setTextCursor(cursor)
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    qtbot.keyClicks(editor, "Section one")
    doc = editor.to_document()
    assert doc.blocks[0].kind == "heading"
    assert doc.blocks[1].kind == "paragraph"
    assert doc.blocks[1].text == "Section one"


# --------------------------------------------------------------------------- pictures
LEFT = Picture("processed/page-001-picture-1.png", 330, 330, 300, "left")
RIGHT = Picture("processed/page-001-picture-2.png", 330, 330, 300, "right")
BANNER = Picture("processed/page-001-picture-3.png", 2040, 260, 300, "center")


def _with_pictures() -> EditableDocument:
    return EditableDocument([
        Block("picture", pictures=[BANNER]),
        Block("paragraph", [Run("Republika", "0:0"), Run(" "), Run("ng", "0:1"), Run("\n"),
                            Run("Pilipinas", "0:2", weak=True)], pictures=[LEFT, RIGHT]),
        Block("paragraph", [Run("Katibayan", "0:3")]),
    ])


@pytest.fixture
def picture_editor(qtbot, tmp_path: Path) -> DocumentEditor:
    (tmp_path / "processed").mkdir()
    for picture in (LEFT, RIGHT):  # the banner file is missing on purpose
        Image.new("RGB", (picture.width, picture.height), (24, 64, 128)).save(
            tmp_path / picture.path)
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    widget.load(_with_pictures(), {"0:0": "Republika", "0:1": "ng", "0:2": "Pilipinas",
                                   "0:3": "Katibayan"}, image_root=tmp_path)
    return widget


def _picture_positions(editor: DocumentEditor) -> list[int]:
    count = editor.document().characterCount()
    return [p for p in range(count) if editor.picture_at(p) == p]


def test_pictures_round_trip_through_the_editor(picture_editor) -> None:
    assert picture_editor.picture_count() == 3  # a missing file shows a grey box
    doc = picture_editor.to_document()
    assert doc == _with_pictures()
    assert picture_editor.weak_refs() == {"0:2"}
    assert not picture_editor.is_dirty()


def test_text_beside_pictures_stays_editable(picture_editor) -> None:
    assert picture_editor.select_ref("0:2")
    picture_editor.textCursor().insertText("Pilipinas!")
    row = picture_editor.to_document().blocks[1]
    assert row.text == "Republika ng\nPilipinas!" and row.pictures == [LEFT, RIGHT]
    assert not any(r.weak for r in row.runs)


def test_removing_pictures(picture_editor) -> None:
    banner, left, right = _picture_positions(picture_editor)
    assert picture_editor.remove_picture(right)
    assert picture_editor.is_dirty()
    assert picture_editor.to_document().blocks[1].pictures == [LEFT]
    assert picture_editor.remove_picture(left)
    assert picture_editor.remove_picture(banner)
    assert not picture_editor.remove_picture(banner)  # nothing there any more
    doc = picture_editor.to_document()
    assert [(b.kind, b.pictures) for b in doc.blocks] == [("paragraph", []), ("paragraph", [])]
    assert doc.blocks[0].text == "Republika ng\nPilipinas"
    picture_editor.undo()
    assert picture_editor.picture_count() == 1


def test_row_without_text_becomes_a_picture_line(qtbot) -> None:
    editor = DocumentEditor()
    qtbot.addWidget(editor)
    editor.load(EditableDocument([Block("paragraph", [Run("Logo", "0:0")],
                                        pictures=[LEFT, RIGHT])]), {"0:0": "Logo"})
    assert editor.select_ref("0:0")
    editor.textCursor().removeSelectedText()
    (line,) = editor.to_document().blocks
    assert line.kind == "picture" and line.pictures == [LEFT, RIGHT]


# --------------------------------------------------------------------------- spacing
def _measured() -> EditableDocument:
    """Spacing and margins measured on the scan, which the editor must hand back unchanged."""
    a4 = PageSetup(width=8.27, height=11.69, top=0.75, bottom=0.75, left=0.8, right=0.8)
    return EditableDocument([
        Block("picture", pictures=[BANNER], space_before=0.0),
        Block("paragraph", [Run("Republika", "0:0")], pictures=[LEFT, RIGHT], space_before=12.0,
              line_spacing=16.5),
        Block("heading", [Run("KATIBAYAN", "0:1")], level=1, space_before=20.0,
              line_spacing=16.5, alignment="center"),
        Block("paragraph", [Run("Ito", "0:2"), Run(" "), Run("ay", "0:3")], space_before=12.5,
              line_spacing=16.5, first_indent=36.0, alignment="justify"),
        Block("paragraph", [Run("MARIA", "0:4"), Run("\n"), Run("Kapitan", "0:5")],
              space_before=43.0, line_spacing=16.5, indent=336.0, alignment="left"),
        Block("table", rows=[["Blg.", "Pangalan"], ["1", "Maria"]], space_before=14.0,
              column_widths=[72.0, 216.0]),
        Block("page_break", page=1),
        Block("paragraph", [Run("Ikalawa", "1:0")], page=1),
    ], [a4, None])


def test_measured_spacing_and_margins_survive_the_editor(qtbot, tmp_path: Path) -> None:
    (tmp_path / "processed").mkdir()
    for picture in (LEFT, RIGHT):
        Image.new("RGB", (picture.width, picture.height), (24, 64, 128)).save(
            tmp_path / picture.path)
    editor = DocumentEditor()
    qtbot.addWidget(editor)
    refs = {"0:0": "Republika", "0:1": "KATIBAYAN", "0:2": "Ito", "0:3": "ay", "0:4": "MARIA",
            "0:5": "Kapitan", "1:0": "Ikalawa"}
    editor.load(_measured(), refs, image_root=tmp_path)
    assert editor.to_document() == _measured()
    assert editor.select_ref("0:2")
    block_format = editor.textCursor().blockFormat()
    assert block_format.alignment() & Qt.AlignmentFlag.AlignJustify
    assert block_format.textIndent() > 0  # the first-line indent is shown
    editor.textCursor().insertText("Ito'y")
    edited = editor.to_document().blocks[3]
    assert edited.text == "Ito'y ay"
    assert (edited.first_indent, edited.alignment, edited.space_before) == (36.0, "justify", 12.5)


def test_automatic_changes_are_marked_kept_and_dropped_when_edited(qtbot) -> None:
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    doc = _sample()
    doc.blocks[1].runs[2] = Run("ng", "0:3", ai_from="nq")
    doc.blocks[4].runs[2] = Run("ito", "1:1", ai_from="it0")
    widget.load(doc, {**OCR_TEXT, "0:3": "nq", "1:1": "it0"})
    assert widget.ai_count() == 2
    kept = [(r.text, r.ai_from) for b in widget.to_document().blocks for r in b.runs
            if r.ai_from]
    assert kept == [("ng", "nq"), ("ito", "it0")]

    widget.moveCursor(QTextCursor.MoveOperation.Start)
    assert widget.next_ai() and widget.textCursor().selectedText() == "ng"
    assert "nq" in widget.textCursor().charFormat().toolTip()
    assert widget.next_ai() and widget.textCursor().selectedText() == "ito"
    assert widget.next_ai() and widget.textCursor().selectedText() == "ng"  # wraps around
    assert widget.next_ai(backward=True) and widget.textCursor().selectedText() == "ito"

    assert widget.select_ref("0:3")
    widget.textCursor().insertText("nang")  # the person changed it: no longer the AI's word
    assert widget.ai_count() == 1
    assert widget.select_ref("1:1")
    cursor = widget.textCursor()
    cursor.clearSelection()
    cursor.deletePreviousChar()  # deleting a letter counts too
    assert widget.ai_count() == 0
    assert not any(r.ai_from for b in widget.to_document().blocks for r in b.runs)
    assert not widget.next_ai()


BAR = Shape([[(0.0, -14.0), (90.0, -14.0), (96.0, 4.0), (0.0, 4.0)]])
RULE = Shape([[(0.0, 6.0), (500.0, 6.0), (500.0, 9.0), (0.0, 9.0)]])


def _form() -> EditableDocument:
    return EditableDocument([
        Block("heading", [Run("EDUCATION", "0:0", bar=True), Run("	"), Run("SCHOOL", "0:1")],
              level=2, tabs=[(120.5, False)], font_size=8.5, bar_size=16.0, space_before=6.0,
              shapes=[BAR]),
        Block("paragraph", [Run("NAME", "0:2", weak=True), Run("	")], tabs=[(560.0, True)],
              font_size=8.5, space_before=4.0, shapes=[RULE]),
        # a blank answer row: only its tabs, a dotted one and a plain one
        Block("paragraph", [Run("		")], tabs=[(300.0, True), (320.0, False)],
              font_size=8.5, space_before=4.0),
        Block("paragraph", [Run("HISTORY", "0:3", weak=True, bar=True)], bar_size=16.0),
    ])


def test_form_rows_round_trip_through_the_editor(qtbot) -> None:
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    widget.load(_form(), {"0:0": "EDUCATION", "0:1": "SCHOOL", "0:2": "NAME",
                          "0:3": "HISTORY"})
    assert widget.to_document() == _form()
    assert not widget.is_dirty()


def test_a_checked_word_on_a_bar_is_white_on_dark_again(qtbot) -> None:
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    widget.load(_form(), {"0:2": "NAME", "0:3": "HISTORY"})
    assert widget.select_ref("0:3")
    before = widget.textCursor().charFormat()
    assert before.background().color() != QColor(BAR_INK)  # yellow while still to check
    assert widget.mark_checked() == 1
    assert widget.select_ref("0:3")
    fmt = widget.textCursor().charFormat()
    assert (fmt.background().color(), fmt.foreground().color()) == (QColor(BAR_INK), QColor(PAPER))
    block = widget.to_document().blocks[-1]
    assert block.runs[0].bar and not block.runs[0].weak


FORM_TEXT = {"0:0": "EDUCATION", "0:1": "SCHOOL", "0:2": "NAME", "0:3": "HISTORY"}


def test_lines_and_bars_are_drawn_behind_the_rows(qtbot) -> None:
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    widget.resize(900, 400)
    widget.load(_form(), FORM_TEXT)
    widget.show()
    qtbot.waitExposed(widget)
    layout = widget.document().findBlockByNumber(1).layout()
    line = layout.lineAt(0)
    baseline = layout.position().y() + line.y() + line.ascent()
    left = widget.document().documentMargin()
    image = widget.viewport().grab().toImage()
    ratio = image.devicePixelRatio()

    def colour(x_pt: float, y_pt: float) -> QColor:
        x, y = left + x_pt * PT_TO_PX, baseline + y_pt * PT_TO_PX
        return QColor(image.pixel(round(x * ratio), round(y * ratio)))

    assert colour(300.0, 7.5) == QColor(BAR_INK)       # the rule under the row
    assert colour(300.0, 20.0) != QColor(BAR_INK)      # paper below it


def test_a_row_split_in_two_keeps_its_lines_once(qtbot) -> None:
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    widget.load(_form(), FORM_TEXT)
    assert widget.select_ref("0:2")
    cursor = widget.textCursor()
    cursor.setPosition(cursor.selectionEnd())
    cursor.insertBlock()  # Enter after NAME: both halves carry the row's format
    blocks = widget.to_document().blocks
    assert [b.shapes for b in blocks if b.shapes] == [[BAR], [RULE]]


def test_a_tables_cell_words_survive_editing(qtbot) -> None:
    """The mirror copy draws each cell's text where its words were read."""
    widget = DocumentEditor()
    qtbot.addWidget(widget)
    refs = [[["0:0", "0:1"], ["0:2"]], [["0:3"], []]]
    widget.load(EditableDocument([Block("table", rows=[["Due Date", "04/26/22"],
                                                       ["Total", ""]], cell_refs=refs)]),
                {"0:0": "Due", "0:1": "Date", "0:2": "04/26/22", "0:3": "Total"})
    block = widget.document().begin()
    while QTextCursor(block).currentTable() is None:
        block = block.next()
    cursor = QTextCursor(block).currentTable().cellAt(0, 1).lastCursorPosition()
    cursor.insertText("x")
    doc = widget.to_document()
    assert doc.blocks[0].rows[0][1] == "04/26/22x"
    assert doc.blocks[0].cell_refs == refs


def test_marks_are_counted_in_one_walk(qtbot) -> None:
    editor = DocumentEditor()
    qtbot.addWidget(editor)
    runs = [Run("\U0001F600 "), Run("Isidra", "0:1", weak=True), Run(" at "),
            Run("Cruz", "0:2", ai_from="Cruu"), Run(" "), Run("Nvo", "0:3", weak=True)]
    editor.load(EditableDocument([Block("paragraph", runs), Block("paragraph", [Run("x")])]), {})
    weak, changed = editor.marks()
    assert weak == editor.weak_words() and [t for _r, t in weak] == ["Isidra", "Nvo"]
    assert changed == editor.ai_count() == 1
    # the next word after the cursor, then round to the first
    editor.moveCursor(QTextCursor.MoveOperation.Start)
    chosen = []
    for _ in range(3):
        assert editor.next_weak()
        chosen.append(editor.textCursor().selectedText())
    assert chosen == ["Isidra", "Nvo", "Isidra"]
