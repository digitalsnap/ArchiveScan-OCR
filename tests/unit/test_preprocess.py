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
    MAX_READ_SCALE,
    MIN_READ_SCALE,
    SMALL_PRINT,
    PreprocessOptions,
    PreprocessResult,
    _normalise_rect_angle,
    adaptive_threshold,
    estimate_skew,
    find_border_crop,
    preprocess,
    reading_copy,
    reading_scale,
    rotate_by,
    speckle_ratio,
    tall_letter_height,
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


# ------------------------------------------------------------------- dark edges, crooked pages
PAPER, LID = 245, 25
NO_TURN = PreprocessOptions(auto_rotate=False)


def _a4(samples_dir: Path) -> np.ndarray:
    """A synthetic sample on a whole, slightly grey A4 page at 300 DPI."""
    sample = np.minimum(to_gray(_sample(samples_dir, "clean_eng_01.png")), PAPER)
    page = np.full((3508, 2480), PAPER, np.uint8)
    page[100:100 + sample.shape[0], :sample.shape[1]] = sample
    return page


def _laid(page: np.ndarray, degrees: float, around: int, size: tuple[int, int] | None = None
          ) -> np.ndarray:
    """A scan of ``size`` (the page's own) with the page lying ``degrees`` crooked on it and
    the grey level ``around`` beside it."""
    height, width = page.shape
    wide, tall = size or (width, height)
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), degrees, 1.0)
    matrix[:, 2] += (wide - width) / 2, (tall - height) / 2
    return cv2.warpAffine(page, matrix, (wide, tall), flags=cv2.INTER_CUBIC, borderValue=around)


def _dark_strip(page: np.ndarray) -> np.ndarray:
    """The page with the scanner's lid showing as a level strip on its left and top sides."""
    out = page.copy()
    out[:, :110] = LID
    out[:70] = LID
    return out


def _dark_margin(result: PreprocessResult) -> float:
    """Share of dark pixels in the outer 8 mm of the cleaned page."""
    gray = to_gray(result.display)
    outer = np.ones(gray.shape, bool)
    outer[95:-95, 95:-95] = False
    return float((gray[outer] < 100).mean())


def _print_size(gray: np.ndarray) -> tuple[int, int]:
    """Width and height of the box around everything dark."""
    _, _, width, height = cv2.boundingRect((gray < 128).astype(np.uint8))
    return width, height


BED = (2700, 3800)


@pytest.mark.parametrize("degrees", [0.0, 1.0, 2.0, -3.0])
@pytest.mark.parametrize("scan", ["strip", "feeder", "bed"])
def test_dark_edge_is_cut_on_straight_and_on_straightened_pages(
        samples_dir: Path, scan: str, degrees: float) -> None:
    page = _a4(samples_dir)
    image = {"strip": lambda: _dark_strip(_laid(page, degrees, PAPER)),  # crooked print
             "feeder": lambda: _laid(page, degrees, LID),                # crooked sheet, pulled
             "bed": lambda: _laid(page, degrees, LID, BED)}[scan]()      # ... on a dark bed
    result = preprocess(image, NO_TURN, dpi=300)
    assert result.skew == pytest.approx(-degrees, abs=0.1)
    assert abs(estimate_skew(to_gray(result.display))) < 0.1
    assert ("crop" in result.steps) == (scan != "feeder" or degrees != 0)
    assert _dark_margin(result) == 0.0
    # nothing printed is lost: the print reaches as far each way as on the page as it was
    assert _print_size(to_gray(result.display)) == pytest.approx(_print_size(page), abs=8)
    # what the turn added to the page is known, so the paper's size is found (within 5 %)
    tall, wide = result.display.shape[:2]
    assert wide - result.grown[0] == pytest.approx(2480, rel=0.05)
    assert tall - result.grown[1] == pytest.approx(3508, rel=0.05)


def test_dark_edge_is_cut_on_a_colour_scan(samples_dir: Path) -> None:
    colour = np.dstack([_laid(_a4(samples_dir), 2.0, LID, BED)] * 3)
    result = preprocess(colour, NO_TURN, dpi=300)
    assert result.display.shape[2] == 3
    assert "crop" in result.steps and _dark_margin(result) == 0.0


def test_dark_edge_stays_when_cutting_is_off(samples_dir: Path) -> None:
    options = PreprocessOptions(auto_rotate=False, crop_borders=False)
    result = preprocess(_laid(_a4(samples_dir), 2.0, LID), options, dpi=300)
    assert "crop" not in result.steps and result.skew == pytest.approx(-2.0, abs=0.1)
    assert _dark_margin(result) > 0.05


def _with(page: np.ndarray, what: str) -> np.ndarray:
    out = page.copy()
    if what == "heading bar":
        out[330:450] = 40
    elif what == "photo in the corner":
        out[:700, :600] = 45
    elif what == "photo at the foot":
        out[3200:, 900:1800] = 35
    return out


@pytest.mark.parametrize("what", ["", "heading bar", "photo in the corner", "photo at the foot"])
@pytest.mark.parametrize("degrees", [0.0, 2.0, -2.0])
def test_dark_parts_of_the_page_itself_are_not_cut(samples_dir: Path, what: str,
                                                   degrees: float) -> None:
    page = _with(_a4(samples_dir), what)
    whole = _rotated_ccw(page, degrees) if degrees else page
    result = preprocess(whole, NO_TURN, dpi=300)
    assert "crop" not in result.steps
    assert (to_gray(result.display) < 100).sum() == pytest.approx((page < 100).sum(), rel=0.03)


def test_heading_bar_is_kept_when_the_dark_edge_beside_it_is_cut(samples_dir: Path) -> None:
    # the bar runs into the dark edge on both sides
    page = _with(_a4(samples_dir), "heading bar")
    result = preprocess(_laid(page, 2.0, LID), NO_TURN, dpi=300)
    assert "crop" in result.steps
    dark_rows = (to_gray(result.display) < 100).mean(axis=1) > 0.9
    assert dark_rows.sum() == pytest.approx(120, abs=6)
    assert not dark_rows[:200].any() and not dark_rows[-200:].any()


def test_few_lines_are_measured_and_not_the_dark_edge_beside_them() -> None:
    # a certificate with two lines: the slanting edge of the dark side is longer than them
    page = Image.new("L", (2480, 3508), PAPER)
    draw = ImageDraw.Draw(page)
    draw.text((500, 900), "CERTIFICATE OF LIVE BIRTH", fill=20, font=font(90))
    draw.text((700, 1500), "JUAN DELA CRUZ", fill=20, font=font(90))
    for degrees in (1.5, -1.5):
        for size in (None, BED):
            crooked = _laid(np.asarray(page), degrees, LID, size)
            assert estimate_skew(crooked) == pytest.approx(-degrees, abs=0.25)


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


# --------------------------------------------------------------------------- low resolution
def _shrunk_page(samples_dir: Path, dpi: int = 90) -> np.ndarray:
    """A synthetic sample on a whole A4 page at 300 DPI, shrunk the way a chat app does."""
    sample = to_gray(_sample(samples_dir, "clean_eng_01.png"))
    page = np.full((3508, 2480), 255, np.uint8)
    page[300:300 + sample.shape[0], :sample.shape[1]] = sample
    return cv2.resize(page, None, fx=dpi / 300, fy=dpi / 300, interpolation=cv2.INTER_AREA)


def _card(px_per_inch: int = 300) -> np.ndarray:
    """An ID-card-sized item scanned at 300 DPI: small, but its print is not."""
    card = Image.new("L", (round(3.37 * px_per_inch), round(2.13 * px_per_inch)), 255)
    draw = ImageDraw.Draw(card)
    for row, text in enumerate(("REPUBLIKA NG PILIPINAS", "SURNAME  DELA CRUZ",
                                "GIVEN NAMES  JUAN MIGUEL", "DATE OF BIRTH  1990/01/15",
                                "ADDRESS  123 MABINI ST., SAN ISIDRO")):
        draw.text((40, 40 + row * 100), text, fill=0, font=font(36))
    return np.asarray(card).copy()


def test_a_page_shrunk_to_a_small_image_is_measured_and_enlarged(samples_dir: Path) -> None:
    small = _shrunk_page(samples_dir)
    assert small.shape == (1052, 744)
    result = preprocess(small, ALL_OFF)
    assert result.steps == ["dpi:90", "enlarge:3.3"]
    assert result.dpi == 300
    assert abs(result.display.shape[0] - 3508) <= 2 and abs(result.display.shape[1] - 2480) <= 2


def test_small_items_with_ordinary_print_are_not_enlarged(samples_dir: Path) -> None:
    for image in (_card(), to_gray(_sample(samples_dir, "clean_eng_01.png"))):
        result = preprocess(image, ALL_OFF)
        assert result.steps == [] and result.dpi is None
        assert result.display.shape == image.shape


def test_the_dots_of_fill_in_lines_are_not_taken_for_small_print(samples_dir: Path) -> None:
    from tests.form_photo import render_form

    assert tall_letter_height(render_form(dpi=300).image) >= SMALL_PRINT
    assert tall_letter_height(_card()) >= SMALL_PRINT
    assert tall_letter_height(_shrunk_page(samples_dir)) < SMALL_PRINT


def test_small_print_is_read_from_a_larger_copy(samples_dir: Path) -> None:
    from tests.bill_page import render_bill
    from tests.form_photo import render_form

    assert reading_scale(to_gray(_sample(samples_dir, "clean_eng_01.png"))) == 1.0  # 12 pt
    assert reading_scale(_card()) == 1.0                    # ordinary print stays as it is
    assert reading_scale(to_gray(render_form(dpi=300).image)) == 1.0  # dots are not print
    assert reading_scale(np.full((3300, 2550), 255, np.uint8)) == 1.0  # nothing to judge
    bill = to_gray(render_bill(300))                       # 6- to 9-point print
    at_300 = reading_scale(bill)
    assert MIN_READ_SCALE <= at_300 < 2.5
    half = cv2.resize(bill, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    assert reading_scale(half) == pytest.approx(min(MAX_READ_SCALE, 2 * at_300), rel=0.15)
    tiny = cv2.resize(bill, None, fx=0.2, fy=0.2, interpolation=cv2.INTER_AREA)
    assert reading_scale(tiny) == MAX_READ_SCALE           # at most this much


def test_the_larger_copy_keeps_the_form_clean_up() -> None:
    gray = np.full((200, 400), 255, np.uint8)
    cv2.putText(gray, "Due 02/26", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, 0, 1, cv2.LINE_AA)
    cv2.line(gray, (0, 150), (399, 150), 0, 2)             # a table rule
    before = adaptive_threshold(gray)
    cleaned = before.copy()
    cleaned[145:156, :] = 255                              # ... erased by the form clean-up
    big = reading_copy(gray, cleaned, before, 2.0, PreprocessOptions())
    assert big.shape == (400, 800)
    assert (big[290:312, :] == 255).all()                  # the rule stays erased
    assert (big[60:130, 10:220] < 128).sum() > 400         # the letters are there, larger


@pytest.mark.parametrize(("recorded", "steps", "dpi"), [
    (72, ["enlarge:4.0"], 288),   # at most four times
    (100, ["enlarge:3.0"], 300),
    (150, [], None),              # the file's own resolution holds
    (200, [], None),
])
def test_a_page_recorded_at_low_resolution_is_enlarged(samples_dir: Path, recorded: int,
                                                       steps: list[str], dpi: int | None) -> None:
    small = _shrunk_page(samples_dir)
    result = preprocess(small, ALL_OFF, dpi=recorded)
    assert result.steps == steps and result.dpi == dpi
    factor = result.display.shape[1] / small.shape[1]
    assert abs(factor - (dpi or recorded) / recorded) < 0.01


@pytest.mark.ocr
def test_a_shrunk_page_reads_as_well_as_a_scan(samples_dir: Path, engine) -> None:
    from app.engine.pipeline import DEFAULT_THRESHOLD, PipelineOptions, build_document, process_page
    from tests.accuracy.metrics import score

    truth = (samples_dir / "clean_eng_01.txt").read_text(encoding="utf-8")
    page = imageio.PageImage(_shrunk_page(samples_dir), None, 0)
    result = process_page(page, engine, PipelineOptions())
    assert result.dpi == 300 and "enlarge:3.3" in result.steps
    text = build_document([result], DEFAULT_THRESHOLD, {}).plain_text()
    assert score("shrunk", "clean", "eng", truth, text, 0).char_accuracy >= 98  # read: 99.5
