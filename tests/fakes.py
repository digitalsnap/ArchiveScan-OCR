"""Test doubles."""

from __future__ import annotations

import numpy as np

from app.engine.ocr.base import OcrEngine, OcrError, OcrWord, Orientation

FAKE_TEXT = [("Republic", 96.0), ("of", 95.0), ("the", 97.0), ("Philippines", 91.0),
             ("Katibayan", 52.0)]


class FakeEngine(OcrEngine):
    """Deterministic engine: one line of words per page, the last one low-confidence."""

    name = "fake"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def version(self) -> str:
        return "fake 1.0"

    def available_languages(self) -> list[str]:
        return ["ceb", "eng", "fil"]

    def recognize(self, image: np.ndarray, languages: str, dpi: int | None = None
                  ) -> list[OcrWord]:
        self.calls += 1
        if self.fail:
            raise OcrError("simulated engine failure")
        words, x = [], 100
        for n, (text, conf) in enumerate(FAKE_TEXT, 1):
            words.append(OcrWord(text, x, 100, 30 * len(text), 40, conf, 1, 1, 1, n))
            x += 30 * len(text) + 20
        return words

    def detect_orientation(self, image: np.ndarray) -> Orientation:
        return Orientation(0, 0.0)
