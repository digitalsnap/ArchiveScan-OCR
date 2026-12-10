"""Page tools: moving and taking out pages keeps the text; turned, split and put-back pages
are read again, and only they."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.data.models import RecordStatus
from app.engine import imageio, pageops
from app.services.audit import list_audit
from app.services.common import new_uuid
from app.services.document_service import RecordMetadata
from app.services.errors import ConflictError, InvalidStateError, ValidationError
from app.services.page_service import PageEdit
from tests.conftest import make_users
from tests.form_photo import font


def _page(path: Path, label: str, size=(2000, 1300)) -> Path:
    image = Image.new("L", size, 255)
    draw = ImageDraw.Draw(image)
    for row in range(4):
        draw.text((150, 200 + row * 120), f"{label} line {row + 1}", fill=0, font=font(40))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, dpi=(300, 300))
    return path


def _spread(path: Path) -> Path:
    """Two pages scanned side by side: print on each, a plain gap at the fold."""
    image = Image.new("L", (2600, 1300), 255)
    draw = ImageDraw.Draw(image)
    for row in range(6):
        draw.text((150, 150 + row * 150), f"Left page line {row}", fill=0, font=font(40))
        draw.text((1450, 150 + row * 150), f"Right page line {row}", fill=0, font=font(40))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, dpi=(300, 300))
    return path


def _read(services, user, files: list[Path], ref: str = "PG-001") -> int:
    record = services.documents.import_record(user, files, RecordMetadata(ref_no=ref))
    assert services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW
    return record.id


def _name_pages(services, user, record_id: int, names: list[str]) -> None:
    """Put a name at the start of each page's text (a person's edit)."""
    version = services.documents.current_version(record_id)
    document = version.content
    page = 0
    named: set[int] = set()
    for block in document.blocks:
        if block.kind == "page_break":
            page += 1
        elif block.runs and page not in named:
            block.runs[0].text = names[page]
            named.add(page)
    services.documents.save_draft(user, record_id, document, version.version_no)


def _page_names(services, record_id: int) -> list[str]:
    texts = pageops.page_texts(services.documents.current_version(record_id).content)
    return [next((r.text for b in t for r in b.runs if r.text.strip()), "") for t in texts]


def _edits(services, record_id: int, **changes: dict) -> list[PageEdit]:
    return [PageEdit(p.uuid, p.user_rotation, p.part, p.removed_at is not None, p.read_anyway)
            for p in services.documents.pages(record_id, include_removed=True)]


def test_moving_and_taking_out_pages_keeps_the_edited_text(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    rid = _read(services, encoder, [_page(tmp_path / f"p{i}.png", f"Page {i}") for i in (1, 2, 3)])
    _name_pages(services, encoder, rid, ["One", "Two", "Three"])
    one, two, three = services.documents.pages(rid)
    calls = services.processing.engine.calls
    version = services.documents.current_version(rid).version_no

    record = services.pages.apply(encoder, rid, [
        PageEdit(three.uuid), PageEdit(one.uuid), PageEdit(two.uuid, removed=True)],
        base_version_no=version)
    assert record.status == RecordStatus.NEEDS_REVIEW  # nothing to read again
    assert services.processing.engine.calls == calls
    assert _page_names(services, rid) == ["Three", "One"]
    current = services.documents.current_version(rid)
    assert current.source == "edit" and current.version_no == version + 1
    texts = pageops.page_texts(current.content)
    assert {r.ref.split(":")[0] for b in texts[0] for r in b.runs if r.ref} == {"0"}
    assert {r.ref.split(":")[0] for b in texts[1] for r in b.runs if r.ref} == {"1"}
    assert [p.uuid for p in services.documents.pages(rid)] == [three.uuid, one.uuid]
    gone = services.documents.pages(rid, include_removed=True)[-1]
    assert gone.uuid == two.uuid and gone.removed_at and gone.page_no == 3
    assert services.documents.get_record(rid).page_count == 2
    entry = next(e for e in list_audit(services.db) if e.action == "pages_change")
    assert entry.details["removed"] == 1 and entry.details["moved"] >= 1
    assert "One" not in str(entry.details)
    with pytest.raises(ConflictError):  # an older text cannot be changed under someone
        services.pages.apply(encoder, rid, _edits(services, rid), base_version_no=version)


def test_a_turned_page_is_read_again_alone_after_asking(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    rid = _read(services, encoder, [_page(tmp_path / f"p{i}.png", f"Page {i}") for i in (1, 2, 3)])
    _name_pages(services, encoder, rid, ["One", "Two", "Three"])
    one, two, three = services.documents.pages(rid)
    with services.db.transaction() as conn:  # a redaction mark on the page to be turned
        conn.execute("INSERT INTO redactions (uuid, record_id, page_id, left, top, width, height,"
                     " source, created_by, created_at, updated_at)"
                     " VALUES (?, ?, ?, 10, 10, 50, 20, 'hand', ?, 'x', 'x')",
                     (new_uuid(), rid, two.id, encoder.id))
    edits = [PageEdit(one.uuid), PageEdit(two.uuid, rotation=90), PageEdit(three.uuid)]
    with pytest.raises(ValidationError) as asked:
        services.pages.apply(encoder, rid, edits)
    assert asked.value.code == "pages_reread_edits"
    assert services.documents.pages(rid)[1].user_rotation is None  # nothing changed

    record = services.pages.apply(encoder, rid, edits, reread_ok=True)
    assert record.status == RecordStatus.IMPORTED
    entry = next(e for e in list_audit(services.db) if e.action == "pages_change")
    assert entry.details["turned"] == 1 and entry.details["read_again"] == 1
    assert _page_names(services, rid) == ["One", "", "Three"]  # empty until it is read
    with services.db.read() as conn:
        assert conn.execute("SELECT removed_at FROM redactions").fetchone()[0]
    calls = services.processing.engine.calls
    assert services.processing.process_record(rid) == RecordStatus.NEEDS_REVIEW
    # one page read (a second time, enlarged, if its print counts as small), not three
    assert calls + 1 <= services.processing.engine.calls <= calls + 2
    assert _page_names(services, rid) == ["One", "Republic", "Three"]
    pages = services.documents.pages(rid)
    assert not any(p.needs_read for p in pages)
    assert pages[1].height > pages[1].width and pages[0].width > pages[0].height  # turned
    assert services.documents.get_record(rid).ai_state.value in ("skipped", "none")
    entry = next(e for e in list_audit(services.db) if e.action == "ocr_complete")
    assert entry.details["pages_read"] == 1
    paths = [p.display_path for p in pages]
    assert len(set(paths)) == 3 and all(services.documents.abs_path(p).is_file() for p in paths)


def test_a_page_put_back_is_read_without_asking(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    rid = _read(services, encoder, [_page(tmp_path / f"p{i}.png", f"Page {i}") for i in (1, 2)])
    one, two = services.documents.pages(rid)
    services.pages.apply(encoder, rid, [PageEdit(one.uuid), PageEdit(two.uuid, removed=True)])
    _name_pages(services, encoder, rid, ["One"])
    record = services.pages.apply(encoder, rid, [PageEdit(two.uuid), PageEdit(one.uuid)])
    assert record.status == RecordStatus.IMPORTED
    services.processing.process_record(rid)
    assert _page_names(services, rid) == ["Republic", "One"]


def test_a_two_page_spread_is_split_and_joined(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    rid = _read(services, encoder, [_spread(tmp_path / "spread.png")])
    (whole,) = services.documents.pages(rid)
    record = services.pages.apply(encoder, rid, [  # the halves keep the turn read with, as
        PageEdit(whole.uuid, rotation=0, part="left"),  # the Pages window sets them
        PageEdit("", rotation=0, part="right", split_of=whole.uuid)])
    assert record.status == RecordStatus.IMPORTED and record.page_count == 2
    split = next(e for e in list_audit(services.db) if e.action == "pages_change")
    assert split.details["split"] == 1 and split.details.get("turned", 0) == 0
    services.processing.process_record(rid)
    left, right = services.documents.pages(rid)
    assert (left.part, right.part) == ("left", "right") and left.uuid == whole.uuid
    assert right.source_file == whole.source_file
    assert all(abs(p.width - 1300) < 120 for p in (left, right))  # each about half
    assert len(pageops.page_texts(services.documents.current_version(rid).content)) == 2

    services.pages.apply(encoder, rid, [PageEdit(whole.uuid)])  # joined again
    (joined,) = services.documents.pages(rid, include_removed=True)
    assert joined.uuid == whole.uuid and joined.part == "" and joined.needs_read
    entry = next(e for e in list_audit(services.db) if e.action == "pages_change")
    assert entry.details["joined"] == 1


def test_changes_that_cannot_be_made(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, reviewer = make_users(services)
    rid = _read(services, encoder, [_page(tmp_path / f"p{i}.png", f"Page {i}") for i in (1, 2)])
    one, two = services.documents.pages(rid)
    for edits, code in (
            ([PageEdit(one.uuid, removed=True), PageEdit(two.uuid, removed=True)],
             "pages_keep_one"),
            ([PageEdit(one.uuid)], "pages_changed"),            # a page left out
            ([PageEdit(one.uuid), PageEdit(one.uuid)], "pages_changed"),
            ([PageEdit(one.uuid, rotation=45), PageEdit(two.uuid)], "pages_changed"),
            ([PageEdit(one.uuid), PageEdit("", part="right", split_of=two.uuid)],
             "pages_changed")):
        with pytest.raises(ValidationError) as error:
            services.pages.apply(encoder, rid, edits)
        assert error.value.code == code
    services.documents.submit_for_review(encoder, rid)
    services.documents.approve(reviewer, rid)
    with pytest.raises(InvalidStateError):  # approved text is final
        services.pages.apply(encoder, rid, [PageEdit(two.uuid), PageEdit(one.uuid)])
    with services.db.transaction() as conn:
        conn.execute("UPDATE records SET status = 'processing' WHERE id = ?", (rid,))
    with pytest.raises(InvalidStateError):  # being read
        services.pages.apply(encoder, rid, [PageEdit(two.uuid), PageEdit(one.uuid)])


def test_pages_of_a_record_not_yet_read_are_just_set(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    record = services.documents.import_record(
        encoder, [_page(tmp_path / f"p{i}.png", f"Page {i}") for i in (1, 2)],
        RecordMetadata(ref_no="PG-002"))
    one, two = services.documents.pages(record.id)
    services.pages.apply(encoder, record.id, [PageEdit(two.uuid, rotation=180),
                                              PageEdit(one.uuid)])
    assert services.documents.current_version(record.id) is None
    services.processing.process_record(record.id)
    pages = services.documents.pages(record.id)
    assert [p.uuid for p in pages] == [two.uuid, one.uuid] and pages[0].user_rotation == 180
    ocr = services.documents.latest_ocr(pages[0].id)
    assert "auto-rotate" not in " ".join(ocr.steps)


def test_a_hand_deleted_page_break_means_reading_everything(fake_services, tmp_path) -> None:
    services = fake_services
    _, encoder, _ = make_users(services)
    rid = _read(services, encoder, [_page(tmp_path / f"p{i}.png", f"Page {i}") for i in (1, 2)])
    version = services.documents.current_version(rid)
    document = version.content
    document.blocks = [b for b in document.blocks if b.kind != "page_break"]
    services.documents.save_draft(encoder, rid, document, version.version_no)
    one, two = services.documents.pages(rid)
    with pytest.raises(ValidationError):
        services.pages.apply(encoder, rid, [PageEdit(two.uuid), PageEdit(one.uuid)])
    services.pages.apply(encoder, rid, [PageEdit(two.uuid), PageEdit(one.uuid)],
                         reread_ok=True)
    calls = services.processing.engine.calls
    services.processing.process_record(rid)
    assert services.processing.engine.calls == calls + 2


@pytest.mark.parametrize("fold", [0.5, 0.45, 0.56])
def test_the_fold_of_a_spread_is_found(fold: float) -> None:
    width = 2600
    at = int(width * fold)

    def spread(gap: int) -> np.ndarray:
        image = np.full((1300, width), 255, np.uint8)
        for y in range(150, 1150, 60):          # lines of print on both pages
            image[y:y + 25, 150:at - gap] = 0
            image[y:y + 25, at + gap:width - 150] = 0
        return image

    assert abs(pageops.gutter(spread(120)) - at) < 120  # in the plain gap: no print is cut
    bound = spread(45)
    bound[:, at - 30:at + 30] = 60                      # print up to a bound book's spine
    assert abs(pageops.gutter(bound) - at) < 45         # at the spine, clear of the print


def test_a_turned_or_split_page_drops_its_pdf_words() -> None:
    from app.engine.ocr.base import OcrWord

    page = imageio.PageImage(np.zeros((100, 200), np.uint8), 300, 0,
                             words=[OcrWord("x", 1, 1, 5, 5, 100, 1, 1, 1, 1)])
    assert pageops.apply(page, None, "").words  # as it is: the PDF's own words
    assert pageops.apply(page, 0, "").words
    turned = pageops.apply(page, 90, "")
    assert turned.image.shape == (200, 100) and turned.words is None
    assert pageops.apply(page, None, "left").words is None
    thumb = pageops.thumbnail(page, 90, "right", size=50)
    assert thumb.ndim == 3 and max(thumb.shape[:2]) <= 50
