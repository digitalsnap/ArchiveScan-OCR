"""Pre-processing: deskew sign, border crop, toggles, noise handling, auto-rotate."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

from app.engine import imageio
from app.engine.ocr.base import Orientation
from app.engine.preprocess import (
    PreprocessOptions,
    _normalise_rect_angle,
    estimate_skew,
    find_border_crop,
    preprocess,
    rotate_by,
    to_gray,
)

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
