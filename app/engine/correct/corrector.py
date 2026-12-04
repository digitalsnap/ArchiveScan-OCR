"""Correct the unsure words of one document: dictionary rule, then the model for ties."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.engine.correct import spans
from app.engine.correct.base import Chooser, ChooserStopped, Question
from app.engine.correct.guards import acceptable
from app.engine.correct.lexicon import Lexicon
from app.engine.correct.spelling import suggest
from app.engine.document import EditableDocument

MAX_QUESTIONS = 40          # per record; the rest stay yellow for the approver
MODEL_TIME_BUDGET_S = 240.0  # per record, model time only


class Cancelled(Exception):
    """Stopped between questions (the program is closing)."""


@dataclass
class CorrectionReport:
    """Counts for the audit log and the review screen (never any record text)."""

    checked: int = 0        # unsure words looked at
    by_dictionary: int = 0  # changed by the dictionary rule
    by_model: int = 0       # changed after the model chose
    asked: int = 0          # questions put to the model
    left: int = 0           # unsure words still to check
    model: str = ""         # model used ("" if none)
    note: str | None = None  # why the model was not used or stopped
    seconds: float = 0.0

    @property
    def changed(self) -> int:
        """Words changed in total."""
        return self.by_dictionary + self.by_model

    def to_details(self) -> dict[str, object]:
        """Plain dict for the audit log."""
        return {"checked": self.checked, "changed_by_dictionary": self.by_dictionary,
                "changed_by_model": self.by_model, "model_questions": self.asked,
                "left_to_check": self.left, "model": self.model or None, "note": self.note,
                "seconds": round(self.seconds, 1)}


class Corrector:
    """Applies the dictionary rule and, for ties, asks a :class:`Chooser`."""

    def __init__(self, lexicon: Lexicon, max_questions: int = MAX_QUESTIONS,
                 model_budget_s: float = MODEL_TIME_BUDGET_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.lexicon = lexicon
        self.max_questions = max_questions
        self.model_budget_s = model_budget_s
        self.clock = clock

    def correct(self, document: EditableDocument, chooser: Chooser | None = None,
                extra: Lexicon | None = None, note: str | None = None,
                cancel: threading.Event | None = None) -> CorrectionReport:
        """Change ``document`` in place and report what happened.

        ``extra`` holds words from approved records; ``note`` says why there is no
        chooser (it is kept in the report).
        """
        started = self.clock()
        report = CorrectionReport(note=note)
        local = [Lexicon(spans.confident_words(document))] + ([extra] if extra else [])
        ties: list[tuple[spans.Target, list[str]]] = []
        found = spans.targets(document)
        report.checked = len(found)
        for target in found:
            suggestion = suggest(target.core, self.lexicon, local, target.before)
            if suggestion.kind == "fix" and acceptable(target.core, suggestion.word):
                spans.apply_fix(document, target, suggestion.word)
                report.by_dictionary += 1
            elif suggestion.kind == "choose":
                options = [o for o in suggestion.options if acceptable(target.core, o)]
                if options:
                    ties.append((target, options))
        if ties and chooser is not None:
            report.model = chooser.name
            self._ask(document, chooser, ties, report, cancel)
        elif ties and report.note is None:
            report.note = "model_off"
        report.left = document.weak_count()
        report.seconds = self.clock() - started
        return report

    def _ask(self, document: EditableDocument, chooser: Chooser,
             ties: list[tuple[spans.Target, list[str]]], report: CorrectionReport,
             cancel: threading.Event | None) -> None:
        model_started = self.clock()
        for target, options in ties:
            if cancel is not None and cancel.is_set():
                raise Cancelled
            if report.asked >= self.max_questions:
                report.note = "question_limit"
                return
            if self.clock() - model_started > self.model_budget_s:
                report.note = "time_limit"
                return
            question = Question(target.context, (target.core, *options))
            try:
                answer = chooser.choose(question)
            except ChooserStopped as stop:
                if cancel is not None and cancel.is_set():
                    raise Cancelled from stop  # the helper was ended because we are closing
                report.note = stop.code
                return
            report.asked += 1
            if answer in options and acceptable(target.core, answer):
                spans.apply_fix(document, target, answer)
                report.by_model += 1
