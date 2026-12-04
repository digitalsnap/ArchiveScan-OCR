"""OCR accuracy over the synthetic samples: CER/WER per sample type.

Clean samples must reach at least 98 % character accuracy. Other types have a regression
floor. The full report is printed at the end of the pytest run and saved to
tests/_output/accuracy_report.txt.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.engine import imageio
from app.engine.pipeline import PipelineOptions, build_document, process_page
from tests.accuracy.metrics import LANGUAGE_FOR, Score, report, score
from tests.conftest import ACCURACY_REPORT

pytestmark = [pytest.mark.ocr, pytest.mark.accuracy, pytest.mark.slow]

CLEAN_MIN_CHAR_ACCURACY = 98.0
REGRESSION_FLOOR = 90.0
OUTPUT = Path(__file__).resolve().parents[1] / "_output" / "accuracy_report.txt"


def test_accuracy_per_sample_type(engine, samples_dir: Path, manifest, request) -> None:
    pictures: dict[str, tuple[int, int]] = {}  # sample -> (expected, found)

    def run(entry: dict[str, str]) -> Score:
        language = LANGUAGE_FOR[entry["language"]]
        started = time.perf_counter()
        page = imageio.load_pages(samples_dir / entry["file"])[0]
        result = process_page(page, engine, PipelineOptions(languages=language))
        pictures[entry["file"]] = (int(entry.get("pictures", "0")), len(result.figures))
        text = build_document([result], 70).plain_text()
        truth = (samples_dir / entry["truth"]).read_text(encoding="utf-8")
        return score(Path(entry["file"]).stem, entry["type"], language, truth, text,
                     time.perf_counter() - started)

    with ThreadPoolExecutor(max_workers=4) as pool:
        scores = list(pool.map(run, manifest))
    wrong = {name: counts for name, counts in pictures.items() if counts[0] != counts[1]}
    assert not wrong, f"pictures (expected, found): {wrong}"

    text = report(scores)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8")
    request.config.stash[ACCURACY_REPORT] = text

    clean = [s for s in scores if s.kind == "clean"]
    assert clean, "no clean samples"
    for s in clean:
        assert s.char_accuracy >= CLEAN_MIN_CHAR_ACCURACY, f"{s.name}: {s.char_accuracy:.2f}%"
    for s in scores:
        assert s.char_accuracy >= REGRESSION_FLOOR, f"{s.name}: {s.char_accuracy:.2f}%"
