"""Image clean-up before OCR.

Order: auto-rotate (Tesseract OSD) -> find the paper (photos only) -> enlarge (low
resolution only) -> deskew -> border crop -> median denoise -> CLAHE contrast -> adaptive
threshold. The first five change geometry and are applied to the display image too, so OCR
word boxes line up with what the reviewer sees. The last three only change pixel values and
are applied to the OCR image alone.

A page whose resolution is unknown (a phone photo: cameras record no real DPI) is looked at
for paper on a background (:mod:`app.engine.paper`), and its resolution is estimated from
the size of the paper, so page size, margins and the OCR engine's sense of scale are right.
A whole page shrunk to a small image (a copy sent through a chat app) is recognised by its
tiny print and measured the same way. A page under :data:`MIN_READ_DPI` is enlarged to
:data:`ASSUMED_DPI` first: the OCR engine cannot read letters only a few pixels tall.

Small print (a bill's 6-point notes, a statement's table) is read from a copy enlarged
further, until its letters are about :data:`READ_LETTERS` pixels tall (:func:`reading_scale`).
That copy is made from the greyscale page before it is turned black and white
(:func:`reading_copy`): thresholding small letters first loses their shapes. The display
picture keeps its size; the words read are scaled back onto it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np

from app.engine.imageio import LARGEST_PAGE
from app.engine.ocr.base import Orientation
from app.engine.paper import PAPERS, estimate_dpi, find_paper, flatten

OrientationDetector = Callable[[np.ndarray], Orientation]

MIN_OSD_CONFIDENCE = 1.0  # weaker guesses are ignored (the pipeline also checks by reading)
MAX_SKEW_DEGREES = 15.0
MIN_SKEW_DEGREES = 0.15
SPECK_AREA = 15            # px; smaller ink blobs count as specks when judging noise
DESPECKLE_AREA = 8         # px; blobs removed after thresholding (a 300-DPI period is ~30 px)
NOISY_SPECKLE_RATIO = 2.0  # specks per glyph above which thresholding is skipped
ASSUMED_DPI = 300          # resolution assumed for pages that do not record one
GRAINIER = 1.5             # contrast is left alone when it makes a page this much grainier
GRAIN_FLOOR = 0.5          # ... and leaves more specks per glyph than this
MIN_READ_DPI = 150         # pages below this resolution are enlarged to ASSUMED_DPI...
MAX_ENLARGE = 4.0          # ... at most this many times
SMALL_PRINT = 12           # px: tall letters (90th percentile) shorter than this are
                           # shrunk print; 300-DPI pages and ID photos measured 15-37,
                           # a page sent through a chat app at about 90 DPI 8
MIN_LETTERS = 20           # letter-like blobs needed to judge the print size
READ_LETTERS = 30.0        # px: small print is read enlarged until half its letters are
                           # about this tall (a 300-DPI page of 12-point text: 23-27)
MIN_READ_SCALE = 1.5       # ... when that means enlarging it at least this much: ordinary
                           # print is read as it is
MAX_READ_SCALE = 4.0       # ... and at most this much
MAX_READ_PIXELS = 160e6    # the enlarged copy stays under this many pixels
NOT_LETTERS = 0.4          # blobs under this share of the tall letters' height are dots
                           # (fill-in lines), specks or punctuation, not the print's size


@dataclass(frozen=True)
class PreprocessOptions:
    """Which clean-up steps to run. All on by default; each can be turned off in Settings."""

    auto_rotate: bool = True
    find_paper: bool = True   # photos: cut away the background around the paper
    deskew: bool = True
    crop_borders: bool = True
    denoise: bool = True
    contrast: bool = True
    threshold: bool = True


@dataclass
class PreprocessResult:
    """Output of :func:`preprocess`."""

    display: np.ndarray          # geometry-corrected page, original colours
    ocr_image: np.ndarray        # geometry-corrected and enhanced grayscale/binary page
    rotation: int = 0            # clockwise degrees applied by auto-rotate
    skew: float = 0.0            # degrees applied by deskew (positive = counter-clockwise)
    crop: tuple[int, int, int, int] | None = None  # (x, y, w, h) kept after border crop
    steps: list[str] = field(default_factory=list)
    dpi: int | None = None       # the page's resolution when estimated (none recorded) or
                                 # changed by enlarging; None: the file's own holds


def to_gray(image: np.ndarray) -> np.ndarray:
    """Grayscale copy of an RGB or grayscale image."""
    if image.ndim == 2:
        return image
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_RGBA2GRAY)
    return cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)


def rotate_right_angle(image: np.ndarray, clockwise: int) -> np.ndarray:
    """Rotate by a multiple of 90 degrees clockwise."""
    turns = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180,
             270: cv2.ROTATE_90_COUNTERCLOCKWISE}
    code = turns.get(clockwise % 360)
    return image if code is None else cv2.rotate(image, code)


def text_mask(gray: np.ndarray) -> np.ndarray:
    """White-on-black mask of dark (ink) pixels using Otsu's threshold."""
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    _, mask = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    return mask


def _normalise_rect_angle(width: float, height: float, angle: float) -> float:
    """Angle of a minAreaRect's long side, in [-45, 45).

    OpenCV has used two conventions ([-90, 0) before 4.5.1 and again in 5.x, (0, 90] in
    4.5.1-4.x); measuring the long side makes the result the same under both. A negative
    value means the text rises to the right (it was rotated counter-clockwise).
    """
    if width < height:
        angle += 90.0
    return ((angle + 45.0) % 90.0) - 45.0


def estimate_skew(gray: np.ndarray) -> float:
    """Estimate page skew in degrees from minAreaRect over text-line blobs.

    Words are merged into line blobs with a wide horizontal closing; the median long-side
    angle of the line blobs is the skew. Falls back to one minAreaRect over all text
    pixels when fewer than three lines are found. Returns 0.0 when nothing is measurable.
    """
    mask = text_mask(gray)
    w = mask.shape[1]
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, w // 60), 3))
    lines = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    angles: list[float] = []
    weights: list[float] = []
    for contour in contours:
        (_, _), (cw, ch), angle = cv2.minAreaRect(contour)
        long_side, short_side = max(cw, ch), max(1.0, min(cw, ch))
        if long_side < w * 0.08 or long_side / short_side < 6:
            continue
        angles.append(_normalise_rect_angle(cw, ch, angle))
        weights.append(long_side)
    if len(angles) >= 3:
        order = np.argsort(angles)
        cum = np.cumsum(np.asarray(weights)[order])
        median = float(np.asarray(angles)[order][np.searchsorted(cum, cum[-1] / 2)])
    else:
        points = cv2.findNonZero(mask)
        if points is None or len(points) < 50:
            return 0.0
        (_, _), (cw, ch), angle = cv2.minAreaRect(points)
        median = _normalise_rect_angle(cw, ch, angle)
    if abs(median) > MAX_SKEW_DEGREES:
        return 0.0
    return median


def rotate_by(image: np.ndarray, degrees: float) -> np.ndarray:
    """Rotate counter-clockwise by ``degrees`` around the centre, growing the canvas, white fill."""
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
    new_w, new_h = int(h * sin + w * cos), int(h * cos + w * sin)
    matrix[0, 2] += new_w / 2 - w / 2
    matrix[1, 2] += new_h / 2 - h / 2
    fill = (255, 255, 255) if image.ndim == 3 else 255
    return cv2.warpAffine(image, matrix, (new_w, new_h), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=fill)


def deskew_angle_to_apply(measured: float) -> float:
    """Rotation (counter-clockwise degrees) that cancels a measured skew.

    A page whose lines rise to the right measures negative and needs a clockwise turn,
    i.e. a negative counter-clockwise rotation: the correction equals the measurement.
    """
    return measured


def find_border_crop(gray: np.ndarray, dark: int = 70, min_fraction: float = 0.6
                     ) -> tuple[int, int, int, int] | None:
    """Box (x, y, w, h) that drops dark scanner-lid borders along the page edges.

    Rows/columns are trimmed from each edge while more than ``min_fraction`` of their
    pixels are darker than ``dark``. Returns None when there is nothing to trim.
    """
    h, w = gray.shape
    dark_rows = (gray < dark).mean(axis=1) > min_fraction
    dark_cols = (gray < dark).mean(axis=0) > min_fraction

    def run_length(flags: np.ndarray) -> int:
        n = 0
        while n < len(flags) and flags[n]:
            n += 1
        return n

    top, bottom = run_length(dark_rows), run_length(dark_rows[::-1])
    left, right = run_length(dark_cols), run_length(dark_cols[::-1])
    if top + bottom + left + right == 0:
        return None
    # step past the soft shadow between lid and paper
    pad = max(4, min(h, w) // 200)
    x0 = min(w - 1, left + pad if left else 0)
    y0 = min(h - 1, top + pad if top else 0)
    x1 = max(x0 + 1, w - right - (pad if right else 0))
    y1 = max(y0 + 1, h - bottom - (pad if bottom else 0))
    if (x1 - x0) < w * 0.5 or (y1 - y0) < h * 0.5:
        return None
    return (x0, y0, x1 - x0, y1 - y0)


def adaptive_threshold(gray: np.ndarray) -> np.ndarray:
    """Gaussian adaptive threshold (black text on white) after a light 3x3 smoothing."""
    smooth = cv2.GaussianBlur(gray, (3, 3), 0)
    block = max(15, (min(smooth.shape) // 60) | 1)
    return cv2.adaptiveThreshold(smooth, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY, block, 15)


def speckle_ratio(binary: np.ndarray) -> float:
    """Tiny ink specks per glyph-sized blob. ~0 for clean pages, >10 for grainy scans."""
    _, _, stats, _ = cv2.connectedComponentsWithStats(255 - binary, connectivity=8)
    areas = stats[1:, cv2.CC_STAT_AREA]
    return float((areas < SPECK_AREA).sum()) / max(1, int((areas >= SPECK_AREA).sum()))


def despeckle(binary: np.ndarray, max_area: int = DESPECKLE_AREA) -> np.ndarray:
    """Remove isolated ink blobs smaller than ``max_area`` pixels from a binary page."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(255 - binary, connectivity=8)
    if count <= 1:
        return binary
    small = stats[:, cv2.CC_STAT_AREA] < max_area
    small[0] = False
    out = binary.copy()
    out[small[labels]] = 255
    return out


def enhance(gray: np.ndarray, options: PreprocessOptions, steps: list[str]) -> np.ndarray:
    """Median denoise, CLAHE contrast and adaptive threshold, as enabled.

    Contrast is not raised on a page that thresholds cleanly without it but clearly grainier
    with it (``GRAINIER``): on an ID or certificate with a pattern printed behind its text,
    it brings out the pattern and the text reads worse (step ``contrast:skipped-grainy``).
    Faded pages, photos of plain paper and scans too grainy to threshold either way (whose
    contrast-raised greyscale Tesseract reads best) still get it.

    Thresholding a grainy scan turns grain into thousands of specks that wreck OCR, so
    when the binarised page is speckle-dominated the cleaned grayscale is kept instead and
    Tesseract binarises it itself (step recorded as ``threshold:skipped-noisy``).
    """
    out = gray
    if options.denoise:
        out = cv2.medianBlur(out, 3)
        steps.append("denoise")
    binary: np.ndarray | None = None
    if options.contrast:
        boosted = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(out)
        plain, sharp = adaptive_threshold(out), adaptive_threshold(boosted)
        grain = speckle_ratio(plain)
        if grain <= NOISY_SPECKLE_RATIO and speckle_ratio(sharp) > max(GRAINIER * grain,
                                                                        GRAIN_FLOOR):
            binary = plain
            steps.append("contrast:skipped-grainy")
        else:
            out, binary = boosted, sharp
            steps.append("contrast")
    if options.threshold:
        binary = adaptive_threshold(out) if binary is None else binary
        if speckle_ratio(binary) > NOISY_SPECKLE_RATIO:
            steps.append("threshold:skipped-noisy")
        else:
            out = despeckle(binary)
            steps.append("threshold")
    return out


def too_big_for_assumed_dpi(width: int, height: int) -> bool:
    """True when a page this many pixels across would be larger than any paper at 300 DPI."""
    short, long_ = sorted((width, height))
    return short / ASSUMED_DPI > LARGEST_PAGE[0] or long_ / ASSUMED_DPI > LARGEST_PAGE[1]


def too_small_for_assumed_dpi(width: int, height: int) -> bool:
    """True when a page this many pixels across would be smaller than any paper at 300 DPI."""
    short, long_ = sorted((width, height))
    return (short / ASSUMED_DPI < min(p[0] for p in PAPERS)
            and long_ / ASSUMED_DPI < min(p[1] for p in PAPERS))


def letter_heights(gray: np.ndarray) -> np.ndarray:
    """Heights in px of the letter-like ink blobs on the page."""
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    flat = cv2.divide(gray, background, scale=255)
    _, ink = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    w, h = stats[1:, cv2.CC_STAT_WIDTH], stats[1:, cv2.CC_STAT_HEIGHT]
    area = stats[1:, cv2.CC_STAT_AREA]
    fill = area / np.maximum(1, w * h)
    letters = ((h >= 3) & (h <= min(150, 0.2 * gray.shape[0])) & (w <= 3 * h) & (area >= 6)
               & (fill > 0.15) & (fill < 0.9))
    return h[letters]


def tall_letter_height(gray: np.ndarray) -> float | None:
    """Height in px of the taller letters (capitals, ascenders: the 90th percentile of
    letter-like ink blobs), or None with too few blobs. The tall ones are measured because
    the dots of fill-in lines can outnumber the letters."""
    heights = letter_heights(gray)
    if len(heights) < MIN_LETTERS:
        return None
    return float(np.percentile(heights, 90))


def reading_scale(gray: np.ndarray) -> float:
    """How many times the page is enlarged for reading: small print until half its letters
    are about READ_LETTERS px tall, 1.0 for ordinary print (or too few letters to judge).
    The dots of a form's fill-in lines are left out of the count (``NOT_LETTERS``)."""
    heights = letter_heights(gray)
    if len(heights) < MIN_LETTERS:
        return 1.0
    letters = heights[heights >= NOT_LETTERS * np.percentile(heights, 90)]
    scale = min(MAX_READ_SCALE, READ_LETTERS / max(1.0, float(np.median(letters))))
    pixels = gray.shape[0] * gray.shape[1]
    scale = min(scale, (MAX_READ_PIXELS / max(1, pixels)) ** 0.5)
    return round(scale, 2) if scale >= MIN_READ_SCALE else 1.0


def reading_copy(gray: np.ndarray, cleaned: np.ndarray, before: np.ndarray, scale: float,
                 options: PreprocessOptions | None = None) -> np.ndarray:
    """The page to read, ``scale`` times larger: ``gray`` (the display page in greyscale)
    enlarged, then cleaned up as :func:`enhance` does, so small letters keep their shapes.
    What the form clean-up erased from ``cleaned`` (compared with ``before``, the cleaned
    page it started from: rules, dots, box walls, dark bars) is erased here too; the white
    letters of a dark bar are turned black again on the larger copy by the caller
    (:func:`app.engine.forms.flip_dark_bars`), from the enlarged greyscale."""
    height, width = cleaned.shape[:2]
    size = (round(width * scale), round(height * scale))
    big = enhance(cv2.resize(gray, size, interpolation=cv2.INTER_CUBIC),
                  options or PreprocessOptions(), [])
    changed = (cleaned != before) & (cleaned == 255)
    if changed.any():
        where = cv2.resize(changed.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST) > 0
        big[where] = 255
    return big


def _small_print(image: np.ndarray) -> bool:
    height = tall_letter_height(to_gray(image))
    return height is not None and height < SMALL_PRINT


def enlarge(image: np.ndarray, dpi: int) -> tuple[np.ndarray, int, float]:
    """``image`` enlarged towards ASSUMED_DPI (at most MAX_ENLARGE times) when it is under
    MIN_READ_DPI, its resolution afterwards, and the factor (1.0: left as it is)."""
    if dpi >= MIN_READ_DPI:
        return image, dpi, 1.0
    factor = min(MAX_ENLARGE, ASSUMED_DPI / max(1, dpi))
    height, width = image.shape[:2]
    big = cv2.resize(image, (round(width * factor), round(height * factor)),
                     interpolation=cv2.INTER_CUBIC)
    return big, round(dpi * factor), factor


def preprocess(
    image: np.ndarray,
    options: PreprocessOptions | None = None,
    detect_orientation: OrientationDetector | None = None,
    dpi: int | None = None,
) -> PreprocessResult:
    """Run the enabled clean-up steps on a copy of ``image`` (never modified in place).

    ``dpi`` is the resolution the file records, or None when it records none (photos);
    only then is the paper looked for and the resolution estimated (``result.dpi``). A page
    under MIN_READ_DPI is enlarged, and ``result.dpi`` is then its new resolution.
    """
    opts = options or PreprocessOptions()
    display = image.copy()
    steps: list[str] = []
    rotation = 0
    skew = 0.0
    crop = None

    if opts.auto_rotate and detect_orientation is not None:
        probe = cv2.medianBlur(to_gray(display), 3)
        found = detect_orientation(probe)
        if found.rotate in (90, 180, 270) and found.confidence >= MIN_OSD_CONFIDENCE:
            display = rotate_right_angle(display, found.rotate)
            rotation = found.rotate
            steps.append(f"rotate:{rotation}")

    estimated = None
    if dpi is None:
        paper = find_paper(to_gray(display)) if opts.find_paper else None
        if paper is not None:
            display = flatten(display, paper)
            steps.append("paper:flatten" if paper.corners is not None else "paper:cut")
        height, width = display.shape[:2]
        if (paper is not None or too_big_for_assumed_dpi(width, height)
                or (too_small_for_assumed_dpi(width, height) and _small_print(display))):
            estimated = estimate_dpi(width, height)
            steps.append(f"dpi:{estimated}")

    known = dpi if dpi is not None else estimated
    if known is not None:
        display, resolution, factor = enlarge(display, known)
        if factor > 1:
            estimated = resolution
            steps.append(f"enlarge:{factor:.1f}")

    if opts.deskew:
        measured = estimate_skew(to_gray(display))
        if abs(measured) >= MIN_SKEW_DEGREES:
            skew = deskew_angle_to_apply(measured)
            display = rotate_by(display, skew)
            steps.append(f"deskew:{skew:.2f}")

    if opts.crop_borders:
        crop = find_border_crop(to_gray(display))
        if crop is not None:
            x, y, w, h = crop
            display = display[y:y + h, x:x + w].copy()
            steps.append("crop")

    ocr_image = enhance(to_gray(display), opts, steps)
    return PreprocessResult(display=display, ocr_image=ocr_image, rotation=rotation,
                            skew=skew, crop=crop, steps=steps, dpi=estimated)
