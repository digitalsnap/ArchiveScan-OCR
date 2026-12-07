"""Tesseract 5 (LSTM) adapter. The only module that imports pytesseract."""

from __future__ import annotations

import functools
import os
from pathlib import Path

import numpy as np
import pytesseract
from PIL import Image
from pytesseract import Output, TesseractError, TesseractNotFoundError

from app import config
from app.engine.ocr.base import (
    EngineUnavailableError,
    OcrEngine,
    OcrError,
    OcrWord,
    Orientation,
    join_line,
)

PAGE_TIMEOUT_S = 180
OSD_TIMEOUT_S = 60
DEFAULT_DPI = 300


class TesseractEngine(OcrEngine):
    """Runs the Tesseract executable through pytesseract with ``--oem 1`` (LSTM only)."""

    name = "tesseract"

    def __init__(
        self,
        executable: Path | None = None,
        tessdata_dir: Path | None = None,
        threads_per_page: int = 1,
    ) -> None:
        exe = executable or config.find_tesseract()
        if exe is None or not Path(exe).is_file():
            raise EngineUnavailableError("Tesseract executable not found")
        self.executable = Path(exe)
        self.tessdata_dir = tessdata_dir or config.find_tessdata(self.executable)
        pytesseract.pytesseract.tesseract_cmd = str(self.executable)
        # Paths with spaces cannot be passed safely through pytesseract's config string on
        # Windows, so the tessdata folder goes through the environment instead.
        if self.tessdata_dir is not None:
            os.environ["TESSDATA_PREFIX"] = str(self.tessdata_dir)
        # Several pages run in parallel; keep each tesseract process single-threaded.
        os.environ["OMP_THREAD_LIMIT"] = str(max(1, threads_per_page))

    @functools.cache  # noqa: B019 - one engine per process; cache lives as long as it does
    def version(self) -> str:
        """For example ``'tesseract 5.4.0.20240606'``."""
        try:
            return f"tesseract {pytesseract.get_tesseract_version()}"
        except (TesseractNotFoundError, OSError) as exc:
            raise EngineUnavailableError("Tesseract could not be started") from exc

    @functools.cache  # noqa: B019
    def available_languages(self) -> list[str]:
        """Installed language codes, excluding the orientation model ``osd``."""
        try:
            langs = pytesseract.get_languages(config="")
        except (TesseractNotFoundError, TesseractError, OSError) as exc:
            raise EngineUnavailableError("Tesseract language list unavailable") from exc
        return sorted(code for code in langs if code != "osd")

    def has_osd(self) -> bool:
        """True when the orientation/script model is installed."""
        try:
            return "osd" in pytesseract.get_languages(config="")
        except (TesseractNotFoundError, TesseractError, OSError):
            return False

    def recognize(self, image: np.ndarray, languages: str, dpi: int | None = None) -> list[OcrWord]:
        """Run ``image_to_data`` and keep every non-empty word with its box and confidence."""
        missing = self.check_languages(languages)
        if missing:
            raise EngineUnavailableError(f"Missing language data: {', '.join(missing)}")
        cfg = f"--oem 1 --psm 3 --dpi {int(dpi or DEFAULT_DPI)}"
        try:
            data = pytesseract.image_to_data(
                Image.fromarray(image), lang=languages, config=cfg,
                output_type=Output.DICT, timeout=PAGE_TIMEOUT_S,
            )
        except TesseractNotFoundError as exc:
            raise EngineUnavailableError("Tesseract executable not found") from exc
        except (TesseractError, RuntimeError, OSError) as exc:
            raise OcrError(f"Tesseract failed: {exc}") from exc
        return _words_from_data(data)

    def read_line(self, image: np.ndarray, languages: str, charset: str | None = None
                  ) -> OcrWord | None:
        """One line of text (``--psm 7``), only the characters in ``charset`` allowed."""
        missing = self.check_languages(languages)
        if missing:
            raise EngineUnavailableError(f"Missing language data: {', '.join(missing)}")
        cfg = "--oem 1 --psm 7"
        if charset:
            cfg += f" -c tessedit_char_whitelist={charset}"
        try:
            data = pytesseract.image_to_data(
                Image.fromarray(image), lang=languages, config=cfg,
                output_type=Output.DICT, timeout=PAGE_TIMEOUT_S,
            )
        except TesseractNotFoundError as exc:
            raise EngineUnavailableError("Tesseract executable not found") from exc
        except (TesseractError, RuntimeError, OSError) as exc:
            raise OcrError(f"Tesseract failed: {exc}") from exc
        return join_line(_words_from_data(data), charset)

    def detect_orientation(self, image: np.ndarray) -> Orientation:
        """Tesseract OSD. Returns rotate=0 when there is too little text to decide."""
        if not self.has_osd():
            return Orientation(0, 0.0)
        try:
            osd = pytesseract.image_to_osd(
                Image.fromarray(image), config="--psm 0 -c min_characters_to_try=10",
                output_type=Output.DICT, timeout=OSD_TIMEOUT_S,
            )
        except (TesseractError, RuntimeError, OSError):
            return Orientation(0, 0.0)
        return Orientation(int(osd.get("rotate", 0)) % 360, float(osd.get("orientation_conf", 0)))


def _words_from_data(data: dict[str, list]) -> list[OcrWord]:
    """Convert pytesseract's column dict into OcrWord objects (word level only)."""
    words: list[OcrWord] = []
    for i, level in enumerate(data["level"]):
        if int(level) != 5:
            continue
        text = str(data["text"][i]).strip()
        if not text:
            continue
        words.append(OcrWord(
            text=text,
            left=int(data["left"][i]), top=int(data["top"][i]),
            width=int(data["width"][i]), height=int(data["height"][i]),
            conf=max(0.0, float(data["conf"][i])),
            block=int(data["block_num"][i]), par=int(data["par_num"][i]),
            line=int(data["line_num"][i]), word=int(data["word_num"][i]),
        ))
    return words
