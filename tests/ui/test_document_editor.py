"""DocumentEditor: EditableDocument -> rich text -> EditableDocument without losing anything."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QTextCursor

from app.engine.document import Block, EditableDocument, Run
from app.ui.document_editor import DocumentEditor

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
    from PySide6.QtCore import Qt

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
