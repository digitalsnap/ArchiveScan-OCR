"""Accuracy helpers shared by the accuracy test and ad-hoc runs."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import jiwer

# Per-sample language used for the accuracy run; the app default is eng+fil.
LANGUAGE_FOR = {"eng": "eng+fil", "fil": "eng+fil", "ceb": "ceb+eng"}


def normalise(text: str) -> str:
    """Compare text the way a reader would: NFC, page markers removed, whitespace collapsed."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"--- Page \d+ ---", " ", text)
    return " ".join(text.split())


@dataclass
class Score:
    """CER/WER for one sample."""

    name: str
    kind: str
    language: str
    cer: float
    wer: float
    seconds: float

    @property
    def char_accuracy(self) -> float:
        """1 - CER, as a percentage."""
        return max(0.0, 1.0 - self.cer) * 100


def score(name: str, kind: str, language: str, truth: str, hypothesis: str,
          seconds: float) -> Score:
    """Score one OCR result against its ground truth."""
    ref, hyp = normalise(truth), normalise(hypothesis)
    return Score(name, kind, language, jiwer.cer(ref, hyp), jiwer.wer(ref, hyp), seconds)


def report(scores: list[Score]) -> str:
    """Per-sample lines and a per-type summary table."""
    lines = ["", "OCR accuracy report (CER/WER after whitespace normalisation)",
             f"{'sample':<22}{'lang':<10}{'char acc':>10}{'CER':>8}{'WER':>8}{'sec':>7}"]
    for s in scores:
        lines.append(f"{s.name:<22}{s.language:<10}{s.char_accuracy:>9.2f}%"
                     f"{s.cer:>8.3f}{s.wer:>8.3f}{s.seconds:>7.1f}")
    lines += ["", f"{'type':<12}{'samples':>8}{'char acc':>11}{'CER':>8}{'WER':>8}"]
    for kind in sorted({s.kind for s in scores}):
        group = [s for s in scores if s.kind == kind]
        cer = sum(s.cer for s in group) / len(group)
        wer = sum(s.wer for s in group) / len(group)
        lines.append(f"{kind:<12}{len(group):>8}{(1 - cer) * 100:>10.2f}%{cer:>8.3f}{wer:>8.3f}")
    return "\n".join(lines)
