"""Loading JPG/PNG/TIFF/PDF scans."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.engine import imageio


def _page(samples_dir: Path) -> Image.Image:
    return Image.open(samples_dir / "clean_eng_01.png").convert("L")


def test_multipage_tiff_yields_every_frame(samples_dir: Path, tmp_path: Path) -> None:
    first = _page(samples_dir)
    path = tmp_path / "three.tif"
    first.save(path, save_all=True, append_images=[first.rotate(180), first],
               compression="tiff_lzw", dpi=(300, 300))
    pages = imageio.load_pages(path)
    assert [p.source_index for p in pages] == [0, 1, 2]
    assert all(p.dpi == 300 for p in pages)
    assert imageio.scan_info(path).pages == 3


def test_pdf_pages_are_rasterised_at_300_dpi(samples_dir: Path, tmp_path: Path) -> None:
    first = _page(samples_dir).convert("RGB")
    path = tmp_path / "two.pdf"
    first.save(path, save_all=True, append_images=[first], resolution=300)
    pages = imageio.load_pages(path)
    assert len(pages) == 2
    assert pages[0].dpi == 300
    assert abs(pages[0].image.shape[1] - first.width) <= 2
    info = imageio.scan_info(path)
    assert info.pages == 2 and not info.low_dpi


def test_low_dpi_is_flagged(samples_dir: Path, tmp_path: Path) -> None:
    path = tmp_path / "low.png"
    _page(samples_dir).resize((1240, 850)).save(path, dpi=(150, 150))
    assert imageio.scan_info(path).low_dpi
    assert imageio.load_pages(path)[0].low_dpi


def test_missing_dpi_is_not_flagged(samples_dir: Path, tmp_path: Path) -> None:
    path = tmp_path / "nodpi.png"
    _page(samples_dir).save(path)
    info = imageio.scan_info(path)
    assert info.dpi is None and not info.low_dpi


def test_non_ascii_path_loads(samples_dir: Path, tmp_path: Path) -> None:
    path = tmp_path / "Parañaque kasulatan.jpg"
    _page(samples_dir).save(path, dpi=(300, 300))
    assert imageio.load_pages(path)[0].image.ndim == 2


def test_rgba_and_16bit_become_8bit(tmp_path: Path) -> None:
    rgba = Image.new("RGBA", (50, 40), (0, 0, 0, 0))
    rgba.save(tmp_path / "a.png")
    arr = imageio.load_pages(tmp_path / "a.png")[0].image
    assert arr.dtype == np.uint8 and arr.shape == (40, 50, 3)
    assert arr.min() == 255  # transparent -> white paper
    deep = Image.fromarray(np.arange(2000, dtype=np.uint16).reshape(40, 50) * 30)
    deep.save(tmp_path / "deep.tif")
    arr16 = imageio.load_pages(tmp_path / "deep.tif")[0].image
    assert arr16.dtype == np.uint8 and arr16.max() == 255


def test_webp_loads(samples_dir: Path, tmp_path: Path) -> None:
    page = _page(samples_dir)
    path = tmp_path / "sent-by-chat.WEBP"
    page.save(path, format="WEBP", lossless=True)
    assert imageio.is_supported(path)
    pages = imageio.load_pages(path)
    assert len(pages) == 1 and pages[0].dpi is None
    assert np.array_equal(pages[0].image[..., 0], np.asarray(page))
    assert imageio.scan_info(path).pages == 1


def test_unsupported_and_corrupt_files_raise(tmp_path: Path) -> None:
    doc = tmp_path / "notes.docx"
    doc.write_bytes(b"PK")
    with pytest.raises(imageio.UnsupportedFileError):
        imageio.load_pages(doc)
    bad = tmp_path / "broken.png"
    bad.write_bytes(b"not an image")
    with pytest.raises(imageio.UnsupportedFileError):
        imageio.load_pages(bad)
    assert not imageio.is_supported(doc)
    assert imageio.is_supported(Path("SCAN.JPEG"))


@pytest.mark.parametrize("content", [b"not a pdf", b"%PDF-1.7\n1 0 obj\n<<", b""])
def test_damaged_pdf_is_reported_not_raised_raw(tmp_path: Path, content: bytes) -> None:
    """The import screen's check of a PDF raises UnsupportedFileError, like loading does
    (a raw pdfium error used to escape and the file was silently not added)."""
    bad = tmp_path / "scan.pdf"
    bad.write_bytes(content)
    with pytest.raises(imageio.UnsupportedFileError):
        imageio.scan_info(bad)
    with pytest.raises(imageio.UnsupportedFileError):
        imageio.load_pages(bad)


def test_save_png_round_trip(tmp_path: Path) -> None:
    arr = np.random.default_rng(1).integers(0, 255, (30, 20, 3), dtype=np.uint8)
    out = tmp_path / "sub" / "p.png"
    imageio.save_png(arr, out, dpi=300)
    assert np.array_equal(imageio.read_image(out), arr)
    assert round(Image.open(out).info["dpi"][0]) == 300
