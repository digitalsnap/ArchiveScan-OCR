"""Correction engine: guard rails, dictionary rule, spans, corrector, word lists, helper."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.engine.correct.base import Chooser, ChooserStopped, Question
from app.engine.correct.corrector import Cancelled, Corrector
from app.engine.correct.guards import acceptable
from app.engine.correct.lexicon import Lexicon, read_traineddata_words
from app.engine.correct.llama_corrector import options_grammar, valid_job
from app.engine.correct.model_helper import ModelHelper
from app.engine.correct.spans import targets
from app.engine.correct.spelling import fix_number, split_token, suggest
from app.engine.document import Block, EditableDocument, Run

ROOT = Path(__file__).resolve().parents[2]
TESSDATA = ROOT / "vendor" / "tesseract" / "tessdata"
WORDS = Lexicon(["Department", "records", "of", "the", "Republic", "Philippines", "CIVIL",
                 "Isidro", "katibayan", "Barangay", "legal", "regal", "for", "any", "mga",
                 "office", "offices", "officer", "civil"])


# --------------------------------------------------------------------------- guard rails
@pytest.mark.parametrize(("ocr", "answer", "ok"), [
    ("Departrnent", "Department", True),
    ("2O16", "2016", True),           # look-alike swap, same length
    ("2O16", "20166", False),         # a number never gains a digit
    ("2015", "2016", False),          # 5 and 6 do not look alike
    ("n0t", "not", True),
    ("records", "rec ords", False),   # one word only
    ("Barangay", "barangay", False),  # letter case alone is not a fix
    ("mga", "mangga", False),         # too far from what was read
    ("katibayau", "katibayan", True),
    ("abc", "", False),
])
def test_guard_rails(ocr: str, answer: str, ok: bool) -> None:
    assert acceptable(ocr, answer) is ok


# --------------------------------------------------------------------------- dictionary rule
def test_dictionary_rule_fixes_keeps_and_ties() -> None:
    assert suggest("Departrnent", WORDS).word == "Department"
    assert suggest("records", WORDS).kind == "keep"
    assert suggest("Barangay", WORDS).kind == "keep"         # any letter case
    assert suggest("CIVlL", WORDS).word == "CIVIL"           # capitals kept
    assert suggest("lsidro", WORDS).word == "Isidro"         # a name keeps its capital
    assert suggest("Iegal", WORDS, before="any").word == "legal"
    assert suggest("2O16", WORDS).word == "2016"
    assert suggest("xyzzy", WORDS).kind == "none"
    tie = suggest("offiee", WORDS)                           # office / offices? one swap: office
    assert tie.kind == "fix" and tie.word == "office"
    choose = suggest("offlcer", Lexicon(["officer", "offices", "offlcers"]))
    assert choose.kind in ("fix", "choose")


def test_page_words_count_as_known() -> None:
    page = Lexicon(["Bagumbayan"])
    assert suggest("Bagumbayan", WORDS).kind == "none"
    assert suggest("Bagumbayan", WORDS, [page]).kind == "keep"


def test_numbers_and_punctuation() -> None:
    assert fix_number("201S") == "2015"
    assert fix_number("Records") is None
    assert split_token("(Departrnent,") == ("(", "Departrnent", ",")
    assert split_token("...") == ("", "...", "")


# --------------------------------------------------------------------------- corrector
def _doc(*words: tuple[str, bool]) -> EditableDocument:
    runs = []
    for n, (text, weak) in enumerate(words):
        if n:
            runs.append(Run(" "))
        runs.append(Run(text, ref=f"0:{n}", weak=weak))
    return EditableDocument([Block(kind="paragraph", runs=runs)])


class PickLast(Chooser):
    name = "fake-model"

    def __init__(self, answer: str | None = None, stop: str | None = None) -> None:
        self.asked: list[Question] = []
        self.answer = answer
        self.stop = stop

    def choose(self, question: Question) -> str:
        if self.stop:
            raise ChooserStopped(self.stop)
        self.asked.append(question)
        return self.answer if self.answer is not None else question.options[-1]


TIE_WORDS = Lexicon(["Republic", "of", "the", "Philippines", "heel", "beet"])


def test_corrector_applies_fixes_and_remembers_the_ocr_reading() -> None:
    doc = _doc(("Republic", False), ("0f", True), ("the", False), ("Philippiues,", True),
               ("Bagnmbayan", True))
    report = Corrector(TIE_WORDS).correct(doc)
    runs = [r for r in doc.blocks[0].runs if r.ref]
    assert [r.text for r in runs] == ["Republic", "of", "the", "Philippines,", "Bagnmbayan"]
    assert runs[1].ai_from == "0f" and not runs[1].weak
    assert runs[3].ai_from == "Philippiues," and runs[3].text.endswith(",")
    assert runs[4].weak and runs[4].ai_from is None           # nothing fits: left yellow
    assert (report.checked, report.by_dictionary, report.left) == (3, 2, 1)
    assert doc.ai_count() == 2
    assert "Philippiues" not in str(report.to_details())       # counts only, no text


def test_model_only_picks_among_options() -> None:
    doc = _doc(("Republic", False), ("beel", True), ("of", False))  # b->h or l->t
    chooser = PickLast()
    report = Corrector(TIE_WORDS).correct(doc, chooser)
    assert len(chooser.asked) == 1
    question = chooser.asked[0]
    assert question.options == ("beel", "beet", "heel")
    assert "[[beel]]" in question.context
    assert report.by_model == 1 and report.model == "fake-model"
    assert doc.blocks[0].runs[2].text == "heel"

    doc = _doc(("Republic", False), ("beel", True))
    report = Corrector(TIE_WORDS).correct(doc, PickLast(answer="something else"))
    assert report.by_model == 0 and doc.weak_count() == 1


def test_model_stop_and_limits_leave_words_for_the_approver() -> None:
    doc = _doc(("beel", True), ("of", False), ("beel", True))
    report = Corrector(TIE_WORDS).correct(doc, PickLast(stop="model_timeout"))
    assert report.note == "model_timeout" and report.left == 2
    report = Corrector(TIE_WORDS, max_questions=1).correct(
        _doc(("beel", True), ("of", False), ("beel", True)), PickLast())
    assert report.by_model == 1 and report.note == "question_limit"
    report = Corrector(TIE_WORDS).correct(_doc(("beel", True)))
    assert report.note == "model_off" and report.left == 1


def test_cancel_between_questions() -> None:
    import threading

    stop = threading.Event()
    stop.set()
    with pytest.raises(Cancelled):
        Corrector(TIE_WORDS).correct(_doc(("beel", True)), PickLast(), cancel=stop)


def test_targets_skip_tables_and_multiword_runs() -> None:
    doc = _doc(("one", True), ("two", False))
    doc.blocks.append(Block(kind="table", rows=[["x"]]))
    doc.blocks[0].runs.append(Run("two words", ref="0:9", weak=True))
    found = targets(doc)
    assert [t.core for t in found] == ["one"]


def test_document_round_trip_keeps_ai_marks_and_reads_old_documents() -> None:
    doc = _doc(("of", False))
    doc.blocks[0].runs[0].ai_from = "0f"
    again = EditableDocument.from_json(doc.to_json())
    assert again.blocks[0].runs[0].ai_from == "0f"
    old = '{"schema": 3, "blocks": [{"kind": "paragraph", "runs": [{"text": "a", "ref": null,' \
          ' "weak": false}]}], "pages": []}'
    assert EditableDocument.from_json(old).blocks[0].runs[0].ai_from is None


# --------------------------------------------------------------------------- word lists
@pytest.mark.skipif(not (TESSDATA / "fil.traineddata").is_file(), reason="no tessdata")
def test_word_lists_come_from_tesseract_language_files() -> None:
    fil = read_traineddata_words(TESSDATA / "fil.traineddata")
    assert len(fil) > 10000 and "katibayan" in {w.lower() for w in fil}
    lexicon = Lexicon.from_tessdata(TESSDATA, ["eng", "fil", "ceb", "xxx"])
    assert "Records" in lexicon and "barangay" in lexicon and "qzxv" not in lexicon


# --------------------------------------------------------------------------- helper process
def _fake(mode: str):
    def command(_runtime: Path, _model: Path, _threads: int):
        return [sys.executable, "-m", "tests.fake_model_helper", mode], ROOT
    return command


def test_helper_protocol_and_close(tmp_path: Path) -> None:
    helper = ModelHelper(tmp_path, tmp_path / "m.gguf", 2, command=_fake("last"))
    question = Question("the [[aug]] office", ("aug", "ang"))
    assert helper.choose(question) == "ang"
    assert helper.choose(Question("ñ [[Parañaque]]", ("Parañaque", "Paranaque"))) == "Paranaque"
    assert helper.running
    helper.close()
    assert not helper.running


@pytest.mark.parametrize(("mode", "code"), [("exit41", "model_load_failed"),
                                            ("refuse", "model_missing"),
                                            ("noload", "model_start"),
                                            ("hang", "model_timeout")])
def test_helper_problems_end_the_process(tmp_path: Path, mode: str, code: str) -> None:
    helper = ModelHelper(tmp_path, tmp_path / "m.gguf", 1, command=_fake(mode),
                         start_timeout=3, answer_timeout=1)
    with pytest.raises(ChooserStopped) as stopped:
        helper.choose(Question("[[aug]]", ("aug", "ang")))
    assert stopped.value.code == code
    assert not helper.running


def test_helper_judges_speed(tmp_path: Path) -> None:
    helper = ModelHelper(tmp_path, tmp_path / "m.gguf", 1, command=_fake("slow:0.15"),
                         slow_average_s=0.05)
    question = Question("[[aug]]", ("aug", "ang"))
    for _ in range(4):
        helper.choose(question)
    assert helper.too_slow
    with pytest.raises(ChooserStopped):
        helper.choose(question)
    helper.close()


def test_worker_rejects_bad_questions() -> None:
    assert valid_job({"id": 1, "context": "x", "options": ["a", "b"]})
    assert not valid_job({"id": 1, "context": "x", "options": ["a"]})
    assert not valid_job({"id": 1, "context": "x", "options": ["a b", "c"]})
    assert not valid_job({"id": 1, "context": 5, "options": ["a", "b"]})
    assert options_grammar(['a"b', "c"]) == 'root ::= "a\\"b" | "c"'
