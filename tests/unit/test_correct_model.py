"""The real language model through the program's own helper process (needs vendor/ai)."""

from __future__ import annotations

import time

import pytest

from app import config, sysinfo
from app.engine.correct.base import Question
from app.engine.correct.model_helper import ModelHelper

PACK = config.find_ai_pack()
pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(PACK is None, reason="vendor/ai not filled "
                                 "(tools/populate_ai.ps1)")]


def test_real_model_picks_one_of_the_options_and_exits() -> None:
    assert PACK is not None
    helper = ModelHelper(PACK.runtime, PACK.model, sysinfo.model_threads(0))
    questions = [
        Question("This is to certify that the [[beel]] of the shoe was repaired.",
                 ("beel", "beet", "heel")),
        Question("Ipinagkaloob ngayong ika-17 ng Marso sa Barangay [[Bagumbayau]].",
                 ("Bagumbayau", "Bagumbayan")),
    ]
    try:
        answers = [helper.choose(q) for q in questions]
        started = time.monotonic()
        again = helper.choose(questions[0])
        seconds = time.monotonic() - started
    finally:
        helper.close()
    # Only the mechanics are tested here; how often the model is right was measured
    # separately (tests/_output/ai-bench). It may keep the OCR reading.
    assert all(a in q.options for a, q in zip(answers, questions, strict=True))
    assert again == answers[0]  # greedy decoding: same question, same answer
    assert seconds < 10, f"{seconds:.1f} s per question"
    assert not helper.running
