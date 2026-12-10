"""ID pages: which kind of ID a page is, the MRZ and its check digits, and the ID rules of
the correction stage. All data is made up (ICAO's specimen state of Utopia)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.engine import idcard
from app.engine.correct.corrector import Corrector
from app.engine.correct.lexicon import Lexicon
from app.engine.document import Block, EditableDocument, Run
from app.engine.idcard import (
    MRZ_CHARS,
    TD1,
    TD2,
    TD3,
    check_digit,
    checks_pass,
    kind_of,
    repair_mrz,
)
from app.engine.imageio import PageImage
from app.engine.ocr.base import OcrWord
from app.engine.pipeline import PipelineOptions, build_document, process_page
from tests.fakes import FakeEngine
from tests.id_photo import mono, render_license, render_passport, snapshot

# the specimens of ICAO Doc 9303 (parts 4 to 6)
TD3_ROWS = ("P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
            "L898902C36UTO7408122F1204159ZE184226B<<<<<10")
TD2_ROWS = ("I<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<", "D231458907UTO7408122F1204159<<<<<<<6")
TD1_ROWS = ("I<UTOD231458907<<<<<<<<<<<<<<<", "7408122F1204159UTO<<<<<<<<<<<6",
            "ERIKSSON<<ANNA<MARIA<<<<<<<<<<")
ID_MODEL_FILE = "eng_id.traineddata"


def test_check_digits_of_the_icao_specimens() -> None:
    assert (check_digit("L898902C3"), check_digit("740812"), check_digit("120415")) == (
        "6", "2", "9")
    assert checks_pass(TD3, TD3_ROWS) and checks_pass(TD2, TD2_ROWS)
    assert checks_pass(TD1, TD1_ROWS)
    assert not checks_pass(TD3, (TD3_ROWS[0], TD3_ROWS[1].replace("7408122", "7408132")))


def test_fields_of_each_format() -> None:
    want = {"number": "L898902C3", "nationality": "UTO", "birth": "740812", "sex": "F",
            "expiry": "120415", "surname": "ERIKSSON", "given": "ANNA MARIA"}
    assert repair_mrz(TD3_ROWS).fields() == want
    assert repair_mrz(TD2_ROWS).fields() == {**want, "number": "D23145890"}
    assert repair_mrz(TD1_ROWS).fields() == {**want, "number": "D23145890"}


@pytest.mark.parametrize("row2", [
    "L8989O2C36UTO7408122F1204159ZE184226B<<<<<10",    # O for 0 in the number
    "L89B9O2C36UTO74O8122F12O4159ZE184226B<<<<<1O",    # B and O in the number, O in dates
    "L898902C36UTO7408122F1204159ZE1842268<<<<<10",    # 8 for B in the personal number
    "L898902C36UTO7408122F1204159ZE184226B<<<<10",     # a filler < lost
    "L898902C36UTO7408122F12O4159ZE184226B<<<<<<10",   # a filler < too many, O for 0
])
def test_look_alikes_and_lost_filler_are_put_right_by_the_check_digits(row2: str) -> None:
    found = repair_mrz([TD3_ROWS[0], row2])
    assert found is not None and found.valid
    assert found.rows == TD3_ROWS


def test_a_names_row_with_junk_filler_is_cleaned() -> None:
    found = repair_mrz(["P<UTOERIKSSON<<ANNA<MARIA<<<<<KC<<<SCSSC", TD3_ROWS[1]])
    assert found is not None and found.rows == TD3_ROWS
    # a lone letter that filler is misread as becomes filler, unless the page prints it
    stray = "P<UTOERIKSSON<<ANNA<MARIA<X<<<<<<<<<<<<<<<<<"
    assert repair_mrz([stray, TD3_ROWS[1]]).rows[0] == TD3_ROWS[0]
    assert repair_mrz([stray, TD3_ROWS[1]], page=["X"]).rows[0] == stray


@pytest.mark.parametrize("row2", [
    "L898902C36UTO7408122F1204158ZE184226B<<<<<10",    # 9 read as 8: not a look-alike
    "L898902C36UTO74081221204159ZE184226B<<<<<10",     # the sex lost: M or F, no check
])
def test_what_the_check_digits_cannot_settle_stays_unsure(row2: str) -> None:
    found = repair_mrz([TD3_ROWS[0], row2])
    assert found is not None and not found.valid


def test_rows_that_fit_no_mrz_format_are_not_an_mrz() -> None:
    assert repair_mrz(["P<UTOERIKSSON<<ANNA", "L898902C3"]) is None


@pytest.mark.parametrize(("words", "form", "kind"), [
    (["SURNAME", "ERIKSSON", TD3_ROWS[0], TD3_ROWS[1]], False, "passport"),
    ([TD3_ROWS[0], TD3_ROWS[1]] + ["word"] * 300, True, "passport"),
    (["REPUBLIC", "OF", "UTOPIA", "PASSPORT", "Surname", "ERIKSSON"], False, "passport"),
    (["DRIVER'S", "LICENSE", "Last", "Name", "REYES"], False, "license"),
    (["Name", "REYES", "Date", "of", "Birth", "1985/03/12", "Sex", "F", "Address", "SAN",
      "JOSE", "Signature"], False, "card"),
    (["Dear", "Sir,", "please", "find", "my", "Address", "and", "Signature", "below."],
     False, None),
    (["DRIVER'S", "LICENSE"] + ["word"] * 120, False, None),       # a long page mentioning it
    (["Name", "Date", "of", "Birth", "Sex", "Address", "Signature"], True, None),  # a form
])
def test_which_kind_of_id(words: list[str], form: bool, kind: str | None) -> None:
    assert kind_of(words, form=form) == kind


class MrzEngine(FakeEngine):
    """Reads each MRZ row as the next of ``rows``."""

    def __init__(self, rows: list[str]) -> None:
        super().__init__()
        self.rows = rows

    def read_line(self, image: np.ndarray, languages: str, charset: str | None = None
                  ) -> OcrWord | None:
        assert charset == MRZ_CHARS and languages == "eng"
        return OcrWord(self.rows.pop(0), 0, 0, 10, 10, 90.0)


def _word(text: str, left: int, top: int, line: int, word: int = 1) -> OcrWord:
    return OcrWord(text, left, top, 20 * len(text), 30, 50.0, 1, 1, line, word)


def test_the_mrz_is_read_again_and_replaces_its_rows() -> None:
    # the second row came out in pieces with no "<" in them, and junk at the end
    words = [_word("SURNAME", 10, 10, 1), _word("ERIKSSON", 10, 60, 2),
             _word("P<UTOERIKSSON<<ANNA<MARIA<<<<<", 10, 300, 3),
             _word("L898902C36UTO7408122F", 10, 345, 4),
             _word("1204159ZE184226B", 450, 345, 4, 2), _word("scssc", 790, 345, 4, 3)]
    engine = MrzEngine([TD3_ROWS[0], TD3_ROWS[1].replace("C36", "C3G")])
    new, found = idcard.read_mrz(engine, [np.full((420, 960), 255, np.uint8)], words)
    assert found is not None and found.valid
    assert [w.text for w in new] == ["SURNAME", "ERIKSSON", *TD3_ROWS]
    assert [w.line for w in new[2:]] == [3, 4] and all(w.conf == idcard.SURE for w in new[2:])


class IdModelEngine(FakeEngine):
    """Reads every page as a passport's data page; may have the model trained on IDs."""

    def __init__(self, installed: bool) -> None:
        super().__init__()
        self.installed = installed
        self.read_with: list[str] = []
        self.mrz_with: list[str] = []

    def available_languages(self) -> list[str]:
        return ["ceb", "eng", "fil", *(["eng_id"] if self.installed else [])]

    def recognize(self, image: np.ndarray, languages: str, dpi: int | None = None
                  ) -> list[OcrWord]:
        self.read_with.append(languages)
        return [_word("PASSPORT", 10, 10, 1), _word(TD3_ROWS[0], 10, 300, 2),
                _word(TD3_ROWS[1], 10, 345, 3)]

    def read_line(self, image: np.ndarray, languages: str, charset: str | None = None
                  ) -> OcrWord | None:
        self.mrz_with.append(languages)
        return None


@pytest.mark.parametrize("installed", [True, False])
def test_id_pages_are_read_with_the_model_trained_on_ids_when_installed(installed: bool
                                                                        ) -> None:
    engine = IdModelEngine(installed)
    page = PageImage(np.full((420, 1000, 3), 255, np.uint8), 300, 0)
    # the page is white: the fake engine reads it, a real page has print
    result = process_page(page, engine, PipelineOptions(skip_blank=False))
    assert "id:passport" in result.steps and "mrz:ok" in result.steps
    assert ("model:eng_id" in result.steps) == installed
    assert engine.read_with[-1] == ("eng_id+fil" if installed else "eng+fil")
    assert set(engine.read_with[:-1] if installed else engine.read_with) == {"eng+fil"}
    assert engine.mrz_with and set(engine.mrz_with) == {"eng_id" if installed else "eng"}


def test_a_page_without_an_mrz_is_left_alone() -> None:
    words = [_word("SURNAME", 10, 10, 1), _word("ERIKSSON", 10, 60, 2)]
    assert idcard.read_mrz(MrzEngine([]), [np.zeros((100, 100), np.uint8)], words) == (
        words, None)


def _doc(*words: str) -> EditableDocument:
    runs: list[Run] = []
    for n, text in enumerate(words):
        if n:
            runs.append(Run(" "))
        runs.append(Run(text, ref=f"0:{n}"))
    return EditableDocument([Block(kind="paragraph", runs=runs)])


def _runs(document: EditableDocument) -> dict[str, Run]:
    return {run.text: run for run in document.blocks[0].runs if run.text.strip()}


def test_dates_and_numbers_on_an_id_are_put_right_or_highlighted() -> None:
    doc = _doc("DRIVER'S", "LICENSE", "Date", "of", "Birth", "O7", "0CT", "1991",
               "2O31/O5/17", "NO3-12-345678", "0+", "7031/05/17", "1985/13/12")
    report = Corrector(Lexicon([])).correct(doc)
    runs = _runs(doc)
    assert report.by_id_rules == 5
    for text, read in (("07", "O7"), ("OCT", "0CT"), ("2031/05/17", "2O31/O5/17"),
                       ("N03-12-345678", "NO3-12-345678"), ("O+", "0+")):
        assert runs[text].ai_from == read and not runs[text].weak
    # no such year or month: highlighted for the approver, not guessed
    assert runs["7031/05/17"].weak and runs["1985/13/12"].weak
    assert runs["7031/05/17"].ai_from is None


def test_a_split_license_number_and_a_block_number_are_put_right() -> None:
    doc = _doc("DRIVER'S", "LICENSE", "Address", "87", "L15", "P2", "SAMPAGUITA", "License",
               "No.", "N03-12-34", "5678", "Blood", "Type", "O+")
    report = Corrector(Lexicon([])).correct(doc)
    text = " ".join(doc.plain_text().split())
    assert "Address B7 L15 P2 SAMPAGUITA" in text and "No. N03-12-345678 Blood" in text
    runs = _runs(doc)
    assert runs["B7"].ai_from == "87"
    assert runs["N03-12-345678"].ai_from == "N03-12-34 5678"   # both pieces as read
    assert report.by_id_rules == 2


def test_the_same_words_on_an_ordinary_page_are_left_alone() -> None:
    words = ("Minutes", "of", "the", "meeting", "held", "O7", "OCT", "1991", "Ref.",
             "NO3-12-345678")
    doc = _doc(*words)
    assert Corrector(Lexicon([])).correct(doc).by_id_rules == 0
    assert [r.text for r in doc.blocks[0].runs if r.text.strip()] == list(words)


def test_printed_number_and_dates_follow_a_valid_mrz() -> None:
    doc = _doc("PASSPORT", "L8989O2C3", "12", "AUG", "1979", "ERIKSON", "ANNA",
               *TD3_ROWS)
    Corrector(Lexicon([])).correct(doc)
    runs = _runs(doc)
    assert runs["L898902C3"].ai_from == "L8989O2C3"
    assert runs["1974"].ai_from == "1979"    # one digit off the MRZ's birth date
    # the MRZ's names have no check digit: a printed name one letter off is only flagged
    assert runs["ERIKSON"].weak and runs["ERIKSON"].ai_from is None
    assert not runs["ANNA"].weak


@pytest.mark.ocr
def test_read_line_allows_only_the_given_characters(engine) -> None:
    image = Image.new("L", (1400, 90), 255)
    ImageDraw.Draw(image).text((20, 20), TD3_ROWS[1], fill=0, font=mono(44))
    word = engine.read_line(np.asarray(image), "eng", charset=MRZ_CHARS)
    assert word is not None and set(word.text) <= set(MRZ_CHARS + " ")
    assert word.text.replace(" ", "") == TD3_ROWS[1]


@pytest.mark.ocr
def test_the_model_trained_on_ids_is_installed(engine) -> None:
    shipped = Path(__file__).resolve().parents[2] / "resources" / "tessdata" / ID_MODEL_FILE
    installed = Path(engine.tessdata_dir or ".") / ID_MODEL_FILE
    assert installed.is_file() and installed.read_bytes() == shipped.read_bytes(), (
        "run tools/populate_vendor.ps1")
    assert "eng_id" in engine.available_languages()


def _best(expected: str, text: str) -> int:
    """Fewest edits between ``expected`` and any stretch of ``text``."""
    previous = [0] * (len(text) + 1)
    for i, e in enumerate(expected, 1):
        current = [i]
        for j, t in enumerate(text, 1):
            current.append(min(previous[j - 1] + (e != t), previous[j] + 1, current[j - 1] + 1))
        previous = current
    return min(previous)


@pytest.mark.ocr
@pytest.mark.parametrize(("render", "kind"), [(render_passport, "passport"),
                                              (render_license, "license")])
def test_photos_of_ids_are_read_as_ids(engine, render, kind: str) -> None:
    page = render()
    result = process_page(PageImage(snapshot(page), None, 0), engine, PipelineOptions())
    assert f"id:{kind}" in result.steps
    assert ("mrz:ok" in result.steps) == bool(page.mrz)
    assert not any(s.startswith(("fill-lines", "dark-bars")) for s in result.steps)
    document = build_document([result], 70)
    Corrector(Lexicon([])).correct(document)
    text = " ".join(document.plain_text().split())
    misses = sum(_best(value, text) for value in page.values)
    assert 1 - misses / sum(len(v) for v in page.values) >= 0.99
