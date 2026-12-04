"""The language-model side of correction, as seen by the corrector and the services.

A :class:`Chooser` answers one :class:`Question` at a time: which of a few spellings fits
the surrounding text. The real one runs the model in a helper process
(:mod:`app.engine.correct.model_helper`); tests use fakes.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Question:
    """Which spelling of an unsure word was printed?"""

    context: str              # nearby text with the word marked [[like this]]
    options: tuple[str, ...]  # the OCR reading first, then real words from the word lists


class ChooserStopped(Exception):
    """The model cannot answer more questions now. ``code`` says why (no record text)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Chooser(ABC):
    """Picks one of the options of a question."""

    name = "chooser"

    @abstractmethod
    def choose(self, question: Question) -> str:
        """One of ``question.options``. Raises ChooserStopped when it cannot answer."""
