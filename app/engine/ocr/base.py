"""OCR engine interface. UI and services depend on this, never on a concrete engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

STYLE_FIELDS = ("font", "size", "weight", "color", "baseline")


class OcrError(RuntimeError):
    """OCR could not be run on a page."""


class EngineUnavailableError(OcrError):
    """The OCR engine (or its language data) is not installed."""


@dataclass(frozen=True)
class OcrWord:
    """One recognised word with its box on the processed page image."""

    text: str
    left: int
    top: int
    width: int
    height: int
    conf: float
    block: int = 0
    par: int = 0
    line: int = 0
    word: int = 0
    cut: str = ""  # "start"/"end": at the image's left/right side; letters may be lost
    at_edge: bool = False  # its ink touches that side: the photo cut through it
    # Only for words taken from a PDF's own text (app.engine.pdftext); empty when read:
    font: str = ""          # the PDF's font name, e.g. "Helvetica-Bold"
    size: float = 0.0       # points
    weight: int = 0         # 400 normal, 700 bold; 0: unknown
    color: str = ""         # "RRGGBB"
    baseline: float = 0.0   # pixels from the top of the page; 0: unknown

    @property
    def right(self) -> int:
        """Right edge in pixels."""
        return self.left + self.width

    @property
    def bottom(self) -> int:
        """Bottom edge in pixels."""
        return self.top + self.height

    @property
    def center(self) -> tuple[float, float]:
        """Centre point (x, y)."""
        return (self.left + self.width / 2, self.top + self.height / 2)

    def to_dict(self) -> dict[str, Any]:
        """Plain dict for JSON storage (the PDF style fields only when set)."""
        data = asdict(self)
        for key in STYLE_FIELDS:
            if not data[key]:
                del data[key]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OcrWord:
        """Rebuild from :meth:`to_dict` output."""
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass(frozen=True)
class Orientation:
    """Clockwise rotation (0/90/180/270) that makes the page upright, with confidence."""

    rotate: int
    confidence: float


@dataclass
class OcrPageResult:
    """Words recognised on one processed page image."""

    page_index: int
    width: int
    height: int
    languages: str
    engine: str
    words: list[OcrWord] = field(default_factory=list)
    rotation: int = 0
    skew: float = 0.0

    @property
    def mean_confidence(self) -> float:
        """Average word confidence (0-100), 0 for an empty page."""
        return float(np.mean([w.conf for w in self.words])) if self.words else 0.0

    def weak_words(self, threshold: float) -> int:
        """Number of words below the confidence threshold."""
        return sum(1 for w in self.words if w.conf < threshold)


class OcrEngine(ABC):
    """Interface every OCR backend implements."""

    name: str = "engine"

    @abstractmethod
    def version(self) -> str:
        """Engine name and version, for provenance in exports."""

    @abstractmethod
    def available_languages(self) -> list[str]:
        """Language codes the engine can use (e.g. ``['ceb', 'eng', 'fil']``)."""

    @abstractmethod
    def recognize(self, image: np.ndarray, languages: str, dpi: int | None = None) -> list[OcrWord]:
        """Recognise words on a grayscale or binary page image."""

    @abstractmethod
    def detect_orientation(self, image: np.ndarray) -> Orientation:
        """Detect the clockwise rotation needed to make the page upright."""

    def read_line(self, image: np.ndarray, languages: str, charset: str | None = None
                  ) -> OcrWord | None:
        """Read ``image`` as one line of text, allowing only the characters in ``charset``
        (all when None). Engines may do better than this default, which reads the image as
        a page and joins its words."""
        return join_line(self.recognize(image, languages), charset)

    def check_languages(self, languages: str) -> list[str]:
        """Return the requested language codes that are not installed."""
        available = set(self.available_languages())
        return [code for code in languages.split("+") if code and code not in available]


def join_line(words: list[OcrWord], charset: str | None = None) -> OcrWord | None:
    """One word holding ``words`` left to right, spaced, as sure as the least sure of them;
    characters outside ``charset`` dropped. None when nothing is left."""
    words = sorted(words, key=lambda w: w.left)
    text = " ".join(w.text for w in words)
    if charset is not None:
        text = "".join(ch for ch in text if ch in charset or ch == " ")
    text = " ".join(text.split())
    if not text:
        return None
    left, top = min(w.left for w in words), min(w.top for w in words)
    right, bottom = max(w.right for w in words), max(w.bottom for w in words)
    return OcrWord(text, left, top, right - left, bottom - top, min(w.conf for w in words),
                   words[0].block, words[0].par, words[0].line, 1)
