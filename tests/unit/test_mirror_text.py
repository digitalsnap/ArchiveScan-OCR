"""Matching the reviewed text back to the words read, for the mirror copy."""

from __future__ import annotations

from app.engine.document import Block, EditableDocument, Run
from app.engine.mirror_text import reviewed_text
from app.engine.ocr.base import OcrWord


def _words(*texts: str, line: int = 1) -> list[OcrWord]:
    return [OcrWord(t, 100 + 80 * i, 100 * line, 60, 30, 90.0, 1, 1, line, i + 1)
            for i, t in enumerate(texts)]


def _para(*runs: Run, page: int = 0) -> Block:
    return Block(kind="paragraph", runs=list(runs), page=page)


def _texts(pages, page: int = 0) -> dict[int, str]:
    return {i: p.text for i, p in pages[page].words.items()}


def test_edited_words_take_the_place_of_the_words_read() -> None:
    words = {0: _words("Total", "Amout", "Due")}
    doc = EditableDocument([_para(Run("Total", "0:0"), Run(" "), Run("Amount", "0:1"),
                                  Run(" "), Run("Due", "0:2", weak=True))])
    pages = reviewed_text(doc, words)
    assert _texts(pages) == {0: "Total", 1: "Amount", 2: "Due"}
    assert pages[0].words[2].weak and not pages[0].words[1].weak


def test_a_deleted_word_is_not_drawn_and_stays_in_the_picture() -> None:
    words = {0: _words("toPM", "Globe")}  # junk read from a logo, then a word
    doc = EditableDocument([_para(Run("Globe", "0:1"))])
    pages = reviewed_text(doc, words)
    assert _texts(pages) == {1: "Globe"}


def test_typed_words_join_the_word_before_and_typed_paragraphs_get_a_line() -> None:
    words = {0: _words("Total", "1,499.00")}
    doc = EditableDocument([
        _para(Run("Total", "0:0"), Run(" due"), Run(" "), Run("1,499.00", "0:1")),
        _para(Run("Checked by the records office")),
    ])
    pages = reviewed_text(doc, words)
    assert _texts(pages) == {0: "Total due", 1: "1,499.00"}
    assert pages[0].typed == [(1, "Checked by the records office")]


def test_a_word_split_by_a_change_of_marks_is_one_word() -> None:
    words = {0: _words("Creda")}
    doc = EditableDocument([_para(Run("Cred", "0:0", weak=True), Run("it", "0:0"))])
    placed = reviewed_text(doc, words)[0].words[0]
    assert placed.text == "Credit" and not placed.weak


def test_words_written_together_keep_no_space() -> None:
    words = {0: _words("Php", "1,499.00")}
    doc = EditableDocument([_para(Run("Php", "0:0"), Run("1,499.00", "0:1"))])
    pages = reviewed_text(doc, words)
    assert pages[0].words[1].glue and not pages[0].words[0].glue


def test_table_cells_are_matched_through_their_words() -> None:
    words = {0: _words("Acount", "Number", "9O0000001", "Cred", "it", "Limlt")}
    table = Block(kind="table", page=0,
                  rows=[["Account Number", "900000001"], ["Credit Limit", ""]],
                  cell_refs=[[["0:0", "0:1"], ["0:2"]], [["0:3", "0:4", "0:5"], []]])
    pages = reviewed_text(EditableDocument([table]), words)
    placed = pages[0].words
    assert _texts(pages) == {0: "Account", 1: "Number", 2: "900000001", 3: "Credit Limit",
                             4: "", 5: ""}
    assert placed[4].absorbed and placed[5].absorbed  # drawn over by "Credit Limit"


def test_older_tables_without_cell_refs_are_lined_up_with_the_unused_words() -> None:
    words = {0: _words("Statement", "Summary") + _words("Total", "1,499.0O", line=2)}
    doc = EditableDocument([
        _para(Run("Statement", "0:0"), Run(" "), Run("Summary", "0:1")),
        Block(kind="table", page=0, rows=[["Total", "1,499.00"]]),
    ])
    assert _texts(reviewed_text(doc, words)) == {0: "Statement", 1: "Summary", 2: "Total",
                                                 3: "1,499.00"}


def test_refs_to_other_pages_and_missing_words_are_kept_apart() -> None:
    words = {0: _words("One"), 1: _words("Two")}
    doc = EditableDocument([_para(Run("One", "0:0")), Block(kind="page_break", page=1),
                            _para(Run("Two", "1:0"), Run(" "), Run("Three", "1:7"), page=1)])
    pages = reviewed_text(doc, words)
    assert _texts(pages, 0) == {0: "One"}
    assert _texts(pages, 1) == {0: "Two Three"}  # no word 7 was read: typed after "Two"


def test_cell_refs_survive_storage() -> None:
    table = Block(kind="table", rows=[["A"]], cell_refs=[[["0:4"]]])
    again = EditableDocument.from_json(EditableDocument([table]).to_json())
    assert again.blocks[0].cell_refs == [[["0:4"]]]
    assert EditableDocument.from_dict({"blocks": [{"kind": "table", "rows": [["A"]]}]}
                                      ).blocks[0].cell_refs == []
