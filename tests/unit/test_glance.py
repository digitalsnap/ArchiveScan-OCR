"""What the loupe and the search results look up: pages, words to check, places of words."""

from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.engine import imageio
from app.services.document_service import RecordMetadata
from app.services.glance_service import fold
from tests.conftest import make_users


def _scan(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("L", (1240, 1754), 255)
    for row in range(12):  # lines of print, so the page is not taken for a blank one
        image.paste(0, (120, 120 + row * 60, 900, 150 + row * 60))
    image.save(path, dpi=(300, 300))
    return path


@pytest.fixture
def record(fake_services, tmp_path):
    """(services, encoder, record id) of a two-page record that was read."""
    _admin, encoder, _reviewer = make_users(fake_services)
    files = [_scan(tmp_path / "in" / n) for n in ("a.png", "b.png")]
    made = fake_services.documents.import_record(encoder, files, RecordMetadata(title="Two"))
    fake_services.processing.process_record(made.id)
    return fake_services, encoder, made.id


def test_letters_are_compared_as_the_search_does() -> None:
    assert fold("PARAÑAQUE") == fold("paranaque") == "paranaque"


def test_a_glance_gives_the_page_and_its_words_to_check(record) -> None:
    services, _encoder, rid = record
    glance = services.glances.glance(rid, 1)
    assert glance.pages == 2 and glance.page is not None and glance.page.page_no == 2
    assert glance.to_check == 2 and len(glance.weak) == 1  # "Katibayan", once on each page
    assert services.glances.glance(rid, 99).page.page_no == 2  # kept inside the record


def test_words_are_found_by_their_corrected_spelling(record) -> None:
    services, encoder, rid = record
    assert [p.page for p in services.glances.find(rid, "philip")] == [0, 1]
    assert services.glances.find(rid, "  ") == []
    version = services.documents.current_version(rid)
    run = next(r for b in version.content.blocks for r in b.runs if "Katibayan" in r.text)
    run.text = "Pagpapatunay"
    services.documents.save_draft(encoder, rid, version.content, version.version_no)
    (place,) = services.glances.find(rid, "pagpapa")
    assert place.page == 0 and place.box[2] > 0
    assert [p.page for p in services.glances.find(rid, "katibayan")] == [1]


# --------------------------------------------------------------------------- small pictures
@pytest.mark.parametrize(("mode", "suffix"), [("RGB", ".jpg"), ("L", ".png"), ("1", ".tif"),
                                              ("P", ".png"), ("RGBA", ".png")])
def test_previews_are_small_and_smooth(tmp_path, mode, suffix) -> None:
    image = Image.new("L", (1600, 2000), 255)
    image.paste(0, (0, 0, 800, 2000))
    path = tmp_path / f"page{suffix}"
    image.convert(mode).save(path)
    small = imageio.page_preview(path, 0, 400)
    assert max(small.shape[:2]) == 400 and small.dtype == np.uint8
    assert small[200, 10].max() < 30 and small[200, -10].min() > 225


def test_previews_of_bad_files_and_pages_are_refused(tmp_path) -> None:
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a picture")
    with pytest.raises(imageio.UnsupportedFileError):
        imageio.page_preview(bad, 0, 400)
    good = _scan(tmp_path / "good.png")
    with pytest.raises(IndexError):
        imageio.page_preview(good, 3, 400)


def test_pdf_pages_can_be_read_from_several_threads(tmp_path) -> None:
    """PDFium itself is not safe in threads: pages are rendered one at a time."""
    page = Image.new("RGB", (1240, 1754), "white")
    path = tmp_path / "four.pdf"
    page.save(path, save_all=True, append_images=[page] * 3, resolution=150)
    failed: list[BaseException] = []

    def work(n: int) -> None:
        try:
            for k in range(6):
                imageio.page_preview(path, (n + k) % 4, 300)
                imageio.scan_info(path)
        except BaseException as exc:
            failed.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert not failed and not any(t.is_alive() for t in threads)
