"""Pre-processing: deskew sign, border crop, toggles, noise handling, auto-rotate."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.engine import imageio
from app.engine.ocr.base import OcrWord, Orientation
from app.engine.pipeline import checked_orientation
from app.engine.preprocess import (
    PreprocessOptions,
    _normalise_rect_angle,
    adaptive_threshold,
    estimate_skew,
    find_border_crop,
    preprocess,
    rotate_by,
    speckle_ratio,
    to_gray,
)
from tests.fakes import FakeEngine
from tests.form_photo import font

ALL_OFF = PreprocessOptions(auto_rotate=False, deskew=False, crop_borders=False,
                            denoise=False, contrast=False, threshold=False)


def _sample(samples_dir: Path, name: str) -> np.ndarray:
    return imageio.load_pages(samples_dir / name)[0].image


def _rotated_ccw(gray: np.ndarray, degrees: float) -> np.ndarray:
    """Rotate counter-clockwise with Pillow (independent of the code under test)."""
    pil = Image.fromarray(gray).rotate(degrees, resample=Image.Resampling.BICUBIC,
                                       expand=True, fillcolor=255)
    return np.asarray(pil)


@pytest.mark.parametrize(
    ("width", "height", "angle", "expected"),
    [
        (1000, 40, -3.0, -3.0),   # OpenCV <4.5.1 and 5.x style, long side first
        (40, 1000, -87.0, 3.0),   # same convention, short side reported first
        (40, 1000, 87.0, -3.0),   # OpenCV 4.5.1-4.x style (0, 90]
        (1000, 40, 3.0, 3.0),
        (1000, 40, 90.0, 0.0),
    ],
)
def test_rect_angle_is_convention_independent(width, height, angle, expected) -> None:
    assert _normalise_rect_angle(width, height, angle) == pytest.approx(expected)


@pytest.mark.parametrize("degrees", [3.0, -3.0, 1.2, -7.5])
def test_deskew_sign_restores_level_text(samples_dir: Path, degrees: float) -> None:
    gray = to_gray(_sample(samples_dir, "clean_eng_01.png"))
    tilted = _rotated_ccw(gray, degrees)
    measured = estimate_skew(tilted)
    # Counter-clockwise tilt (text rising to the right) measures negative.
    assert measured == pytest.approx(-degrees, abs=0.35)
    result = preprocess(tilted, PreprocessOptions(auto_rotate=False, crop_borders=False))
    assert abs(estimate_skew(to_gray(result.display))) < 0.3
    assert any(step.startswith("deskew") for step in result.steps)


def test_level_page_is_not_rotated(samples_dir: Path) -> None:
    result = preprocess(_sample(samples_dir, "clean_fil_01.png"),
                        PreprocessOptions(auto_rotate=False))
    assert result.skew == 0.0
    assert not any(step.startswith("deskew") for step in result.steps)


def test_rotate_by_fills_corners_white() -> None:
    page = np.full((400, 600), 255, np.uint8)
    page[150:250, 100:500] = 0
    out = rotate_by(page, 5.0)
    assert out.shape[0] > 400 and out.shape[1] > 600
    assert out[0, 0] == 255 and out[-1, -1] == 255


def test_border_crop_removes_scanner_edge(samples_dir: Path) -> None:
    gray = to_gray(_sample(samples_dir, "border_fil_01.png"))
    assert gray[:, :40].mean() < 60  # dark lid edge present
    box = find_border_crop(gray)
    assert box is not None
    x, y, w, h = box
    kept = gray[y:y + h, x:x + w]
    assert kept[:, :10].mean() > 200 and kept[:10, :].mean() > 200


def test_clean_page_has_no_border_crop(samples_dir: Path) -> None:
    assert find_border_crop(to_gray(_sample(samples_dir, "clean_eng_01.png"))) is None


def test_all_steps_off_returns_plain_gray_copy(samples_dir: Path) -> None:
    image = _sample(samples_dir, "clean_eng_02.png")
    result = preprocess(image, ALL_OFF)
    assert result.steps == []
    assert np.array_equal(result.ocr_image, to_gray(image))


def test_preprocess_never_modifies_input(samples_dir: Path) -> None:
    image = _sample(samples_dir, "rotated_eng_01.png")
    before = image.copy()
    preprocess(image, PreprocessOptions(auto_rotate=False))
    assert np.array_equal(image, before)


def test_threshold_produces_binary_on_clean_page(samples_dir: Path) -> None:
    result = preprocess(_sample(samples_dir, "clean_eng_01.png"),
                        PreprocessOptions(auto_rotate=False))
    assert "threshold" in result.steps
    assert set(np.unique(result.ocr_image)) <= {0, 255}


def test_threshold_skipped_on_grainy_scan(samples_dir: Path) -> None:
    result = preprocess(_sample(samples_dir, "noisy_eng_01.jpg"),
                        PreprocessOptions(auto_rotate=False))
    assert "threshold:skipped-noisy" in result.steps
    assert len(np.unique(result.ocr_image)) > 2


def test_orientation_detector_is_applied_and_ignored_when_unsure(samples_dir: Path) -> None:
    image = _sample(samples_dir, "clean_eng_01.png")
    sure = preprocess(image, PreprocessOptions(deskew=False),
                      detect_orientation=lambda _: Orientation(90, 9.0))
    assert sure.rotation == 90
    assert sure.display.shape[:2] == image.shape[:2][::-1]
    unsure = preprocess(image, PreprocessOptions(deskew=False),
                        detect_orientation=lambda _: Orientation(90, 0.5))
    assert unsure.rotation == 0


class TopReader(FakeEngine):
    """Says what ``says`` says about orientation; reads well only with the ink at the top."""

    def __init__(self, says: Orientation) -> None:
        super().__init__()
        self.says = says

    def detect_orientation(self, image: np.ndarray) -> Orientation:
        return self.says

    def recognize(self, image: np.ndarray, languages: str, dpi: int | None = None
                  ) -> list[OcrWord]:
        self.calls += 1
        half = image.shape[0] // 2
        upright = (image[:half] < 128).sum() > (image[half:] < 128).sum()
        return [OcrWord("WORD", 60 * n, 10, 50, 20, 90.0) for n in range(5 if upright else 1)]


def _ink_at_top() -> np.ndarray:
    page = np.full((400, 300), 255, np.uint8)
    page[30:70, 40:260] = 0
    return page


def test_a_turn_is_only_made_when_the_turned_page_reads_better() -> None:
    # Tesseract's guess is often wrong on photos (it turned an ID upside down), so the page
    # is read both ways and only turned when the turned page gives more legible words.
    upright, upside_down = _ink_at_top(), np.rot90(_ink_at_top(), 2).copy()
    engine = TopReader(Orientation(180, 5.0))
    assert checked_orientation(engine, "eng")(upright).rotate == 0
    assert checked_orientation(engine, "eng")(upside_down).rotate == 180
    result = preprocess(upside_down, PreprocessOptions(deskew=False, crop_borders=False),
                        detect_orientation=checked_orientation(engine, "eng"))
    assert result.rotation == 180
    assert np.array_equal(result.display, upright)


def test_no_reading_when_the_page_is_said_to_be_upright_or_the_guess_is_weak() -> None:
    for says in (Orientation(0, 9.0), Orientation(180, 0.5)):
        engine = TopReader(says)
        assert checked_orientation(engine, "eng")(_ink_at_top()) == says
        assert engine.calls == 0


def _grainy_page(seed: int = 1) -> np.ndarray:
    """Dark text on a fine grain like the pattern printed behind the text of an ID."""
    noise = cv2.GaussianBlur(np.random.default_rng(seed).normal(0, 1, (900, 1400)), (0, 0), 0.8)
    image = Image.fromarray(np.clip(200 + noise * 6 / noise.std(), 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(image)
    for row in range(6):
        draw.text((60, 80 + row * 130), "SURNAME  DELA CRUZ  1990-01-01", fill=30, font=font(44))
    return np.asarray(image).copy()


ONLY_CLEAN = PreprocessOptions(auto_rotate=False, find_paper=False, deskew=False,
                               crop_borders=False)


def test_contrast_is_left_alone_when_it_brings_out_grain() -> None:
    page = _grainy_page()
    result = preprocess(page, ONLY_CLEAN)
    assert result.steps == ["denoise", "contrast:skipped-grainy", "threshold"]
    boosted = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(cv2.medianBlur(page, 3))
    assert speckle_ratio(result.ocr_image) < 0.5 < speckle_ratio(adaptive_threshold(boosted))


def test_contrast_still_lifts_a_faded_page() -> None:
    faded = Image.new("L", (1400, 900), 235)
    draw = ImageDraw.Draw(faded)
    for row in range(6):
        draw.text((60, 80 + row * 130), "SURNAME  DELA CRUZ  1990-01-01", fill=175, font=font(44))
    result = preprocess(np.asarray(faded).copy(), ONLY_CLEAN)
    assert result.steps == ["denoise", "contrast", "threshold"]


@pytest.mark.ocr
@pytest.mark.parametrize(("turn", "expected"), [
    (cv2.ROTATE_90_CLOCKWISE, 270), (cv2.ROTATE_180, 180),
    (cv2.ROTATE_90_COUNTERCLOCKWISE, 90),
])
def test_tesseract_osd_makes_page_upright(samples_dir: Path, engine, turn, expected) -> None:
    upright = to_gray(_sample(samples_dir, "clean_eng_01.png"))
    turned = cv2.rotate(upright, turn)
    result = preprocess(turned, PreprocessOptions(deskew=False, crop_borders=False),
                        detect_orientation=engine.detect_orientation)
    assert result.rotation == expected
    assert np.array_equal(result.display, upright)
