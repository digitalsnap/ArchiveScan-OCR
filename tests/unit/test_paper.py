"""Finding the paper in phone photos, flattening it, and estimating the resolution."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.engine import imageio
from app.engine.paper import estimate_dpi, even_light, find_paper, flatten
from app.engine.preprocess import PreprocessOptions, preprocess, to_gray
from tests.form_photo import photograph, render_form, tilted_corners

PHOTO = (1500, 2000)  # px, a downsized phone photo (portrait)


def _corner_error(found: np.ndarray, truth: np.ndarray, size: tuple[int, int]) -> float:
    """Largest corner distance, as a share of the photo's long side."""
    return float(np.linalg.norm(found - truth, axis=1).max()) / max(size)


@pytest.mark.parametrize("kind", ["rack", "table"])
def test_whole_page_in_photo_is_found_and_flattened(kind: str) -> None:
    form = render_form(dpi=150)
    photo = photograph(form.image, tilted_corners(*PHOTO), PHOTO, kind=kind)
    paper = find_paper(to_gray(photo.image))
    assert paper is not None and paper.corners is not None
    assert _corner_error(paper.corners, photo.corners, PHOTO) < 0.012
    assert set(paper.sides) == {"top", "bottom", "left", "right"}
    page = flatten(photo.image, paper)
    h, w = page.shape[:2]
    assert h / w == pytest.approx(11 / 8.5, rel=0.03)  # the paper's shape, not the photo's
    # no background left: every edge row and column is paper (light), not rack or table
    gray = to_gray(page).astype(float)
    for strip in (gray[:3], gray[-3:], gray[:, :3], gray[:, -3:]):
        assert strip.mean() > 200


def test_dark_bar_right_across_the_page_does_not_cut_it_in_two() -> None:
    form = render_form(dpi=150, full_width_bar=True)
    photo = photograph(form.image, tilted_corners(*PHOTO), PHOTO)
    paper = find_paper(to_gray(photo.image))
    assert paper is not None and paper.corners is not None
    assert _corner_error(paper.corners, photo.corners, PHOTO) < 0.012


def test_page_running_off_the_sides_is_cut_to_its_top_and_bottom_edges() -> None:
    form = render_form(dpi=150)
    w, h = PHOTO
    # the page is wider than the photo: its left and right edges are not in it
    corners = [(-60, 150), (w + 60, 120), (w + 60, h - 130), (-60, h - 160)]
    photo = photograph(form.image, corners, PHOTO)
    paper = find_paper(to_gray(photo.image))
    assert paper is not None
    assert set(paper.sides) == {"top", "bottom"}
    page = flatten(photo.image, paper)
    gray = to_gray(page).astype(float)
    assert gray[:3].mean() > 200 and gray[-3:].mean() > 200  # the background rows are gone
    assert page.shape[0] < h - 200


def test_photo_of_only_paper_and_scans_are_left_alone() -> None:
    form = render_form(dpi=200)  # the page fills the whole image, as a scan does
    assert find_paper(form.image) is None


def test_even_light_whitens_a_shadow_and_leaves_even_pages_alone() -> None:
    page = np.full((1200, 900), 230, np.uint8)
    page[300:320, 100:800] = 40  # a line of print
    assert even_light(page) is None
    shaded = (page.astype(np.float32) * np.linspace(1.0, 0.55, 900)[None, :]).astype(np.uint8)
    evened = even_light(shaded)
    assert evened is not None
    assert evened[600, 850] > 230                                # shaded paper is white again
    assert evened[310, 700] < evened[600, 700] * 0.4             # print stays dark


@pytest.mark.parametrize(("size", "dpi"), [
    ((2480, 3508), 300),   # A4 at 300 DPI
    ((2550, 3300), 300),   # Letter
    ((2550, 3900), 300),   # Folio (long bond)
    ((1700, 2800), 200),   # Legal at 200
    ((3300, 2550), 300),   # Letter, landscape
])
def test_estimated_dpi_matches_standard_paper(size: tuple[int, int], dpi: int) -> None:
    assert estimate_dpi(*size) == pytest.approx(dpi, abs=2)


def test_camera_placeholder_dpi_is_ignored(tmp_path: Path) -> None:
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (2296, 4080), "white").save(photo, dpi=(72, 72))
    scan = tmp_path / "scan.png"
    Image.new("L", (2550, 3300), 255).save(scan, dpi=(300, 300))
    assert imageio.load_pages(photo)[0].dpi is None  # 72 DPI would be a 57-inch page
    assert imageio.scan_info(photo).dpi is None
    assert imageio.load_pages(scan)[0].dpi == 300


def test_preprocess_finds_paper_only_when_the_resolution_is_unknown() -> None:
    form = render_form(dpi=150)
    photo = photograph(form.image, tilted_corners(*PHOTO), PHOTO)
    options = PreprocessOptions(auto_rotate=False, deskew=False, crop_borders=False,
                                denoise=False, contrast=False, threshold=False)
    found = preprocess(photo.image, options, dpi=None)
    assert "paper:flatten" in found.steps
    paper_width = float(np.linalg.norm(photo.corners[1] - photo.corners[0]))
    assert found.dpi == pytest.approx(paper_width / 8.5, rel=0.05)

    known = preprocess(photo.image, options, dpi=300)  # a scanner said 300 DPI: trust it
    assert not any(step.startswith("paper") for step in known.steps)
    assert known.dpi is None and known.display.shape == photo.image.shape

    off = preprocess(photo.image, PreprocessOptions(auto_rotate=False, find_paper=False),
                     dpi=None)
    assert not any(step.startswith("paper") for step in off.steps)
