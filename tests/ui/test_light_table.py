"""The light table: slides, the loupe, small pictures in the background, and what is let go."""

from __future__ import annotations

import gc
import threading
import time
import weakref
from pathlib import Path

import pytest
import shiboken6
from PIL import Image
from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtTest import QTest

from app import fsutil
from app.config import BootstrapConfig
from app.data.models import AuditEntry, RecordStatus
from app.services.audit import write_audit
from app.services.document_service import RecordMetadata
from app.services.job_manager import JobManager
from app.services.licence_service import LicenceState, LicenceStatus
from app.ui import audit_words, clean_sample, motion
from app.ui.admin_view import AuditTab
from app.ui.common import UiContext
from app.ui.controls import Segments, Switch
from app.ui.import_view import ImportView
from app.ui.licence_dialog import days_tile
from app.ui.loupe import LightPanel, Loupe
from app.ui.main_window import MainWindow
from app.ui.previews import Previews
from app.ui.queue_view import QueueView
from app.ui.review_editor import ReviewEditor
from app.ui.scan_view import ScanView
from app.ui.search_view import SearchView
from app.ui.word_strip import StripWord, WordStrip
from tests.conftest import make_users
from tests.ui.test_smoke import _scan

pytestmark = pytest.mark.ui


@pytest.fixture
def desk(fake_services, qtbot, tmp_path, monkeypatch):
    """(context, record ids): an administrator and three records that were read."""
    monkeypatch.setattr(BootstrapConfig, "save", lambda _self: None)
    admin, encoder, _reviewer = make_users(fake_services)
    ids = []
    for name in ("one.png", "two.png", "three.png"):
        record = fake_services.documents.import_record(
            encoder, [_scan(tmp_path / "in", name)], RecordMetadata(title=f"Ordinance {name}"))
        fake_services.processing.process_record(record.id)
        ids.append(record.id)
    jobs = JobManager(fake_services.processing, workers=1)
    ctx = UiContext(services=fake_services, user=admin, jobs=jobs,
                    config=BootstrapConfig(archive_root=str(fake_services.archive_root)))
    yield ctx, ids
    ctx.close_previews()
    jobs.shutdown()


def _paper(width: int = 800, height: int = 600) -> QPixmap:
    pixmap = QPixmap(width, height)
    pixmap.fill(QColor("white"))
    return pixmap


def _let_go() -> None:
    """Run the deletions Qt has put off, then Python's own."""
    for _ in range(3):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()
        gc.collect()


# --------------------------------------------------------------------------- small pictures
def test_pictures_come_from_the_background_and_stay_in_bounds(desk, qtbot) -> None:
    ctx, ids = desk
    previews = Previews(ctx.services.documents, max_bytes=900_000)
    records = [ctx.services.documents.get_record(i) for i in ids]
    assert previews.slide(records[0]) is None  # not there yet: nothing waits for it
    for record in records:
        with qtbot.waitSignal(previews.ready, timeout=5000):
            previews.slide(record)
    assert previews.slide(records[2]) is not None
    assert previews.bytes_kept() <= 900_000 and not previews._waiting
    worker = previews._thread
    previews.close()
    assert previews.bytes_kept() == 0 and (worker is None or not worker.is_alive())
    assert previews.slide(records[0]) is None and previews._thread is None  # asks no more


def test_a_changed_record_gets_a_new_picture(desk, qtbot) -> None:
    ctx, ids = desk
    docs = ctx.services.documents
    with qtbot.waitSignal(ctx.previews.ready, timeout=5000):
        ctx.previews.glass(docs.get_record(ids[0]))
    glass = ctx.previews.glass(docs.get_record(ids[0]))
    assert glass.to_check == 1 and len(glass.weak) == 1
    version = docs.current_version(ids[0])
    for block in version.content.blocks:
        for run in block.runs:
            run.weak = False
    docs.save_draft(ctx.user, ids[0], version.content, version.version_no)
    record = docs.get_record(ids[0])
    with qtbot.waitSignal(ctx.previews.ready, timeout=5000):
        ctx.previews.glass(record)
    assert ctx.previews.glass(record).to_check == 0


def test_an_unreadable_file_is_answered_once(desk, qtbot, tmp_path) -> None:
    ctx, _ids = desk
    gone = tmp_path / "gone.png"
    with qtbot.waitSignal(ctx.previews.ready, timeout=5000):
        ctx.previews.file_slide(gone)
    assert ctx.previews.file_slide(gone) is None and ctx.previews.file_known(gone)
    assert not ctx.previews._waiting
    ctx.previews.forget_files()
    assert not ctx.previews.file_known(gone)


# --------------------------------------------------------------------------- the loupe
def test_the_loupe_stays_on_the_picture(qtbot, monkeypatch) -> None:
    loupe = Loupe(200)
    qtbot.addWidget(loupe)
    loupe.set_picture(_paper(), 1.0)
    loupe.look_at(0, 0)
    assert 0 < loupe.centre().x() <= loupe.glass_radius()
    monkeypatch.setattr(motion, "allowed", lambda: False)  # Windows shows no animations
    loupe.look_at(400, 300, glide=True)
    assert loupe.centre() == QPointF(400, 300)
    loupe.grab()
    loupe.set_picture(None)
    assert loupe.picture() is None


def test_the_table_keeps_its_surface_only_while_shown(qtbot) -> None:
    panel = LightPanel()
    qtbot.addWidget(panel)
    panel.resize(300, 200)
    panel.show()
    panel.grab()
    assert panel._surface is not None
    panel.hide()
    assert panel._surface is None


def test_the_loupe_on_the_scan_rests_on_the_word_and_goes_with_its_page(qtbot) -> None:
    from app.engine.ocr.base import OcrWord

    view = ScanView()
    qtbot.addWidget(view)
    view.resize(500, 400)
    view.show()
    image = QImage(900, 1200, QImage.Format.Format_RGB888)
    image.fill(Qt.GlobalColor.white)
    words = [OcrWord("Katibayan", 400, 500, 120, 30, 52.0, 1, 1, 1, 1)]
    view._show(QPixmap.fromImage(image), words, {0})
    view.show_loupe(True)
    assert view._loupe.isHidden()  # nothing to rest on yet
    view.highlight_word(0)
    assert view._loupe.isVisible() and view._loupe.centre() == QPointF(460, 515)
    view.clear_page()
    assert view._loupe.picture() is None and view._loupe.isHidden()
    view.show_loupe(False)
    assert view._loupe is None


def test_the_strip_brings_the_chosen_word_into_view(qtbot) -> None:
    strip = WordStrip()
    qtbot.addWidget(strip)
    strip.resize(400, strip.sizeHint().height())
    strip.set_words(_paper(), [StripWord(n, QRectF(n * 20, 10, 60, 20), f"word{n}")
                               for n in range(30)])
    strip.choose(25)
    assert QRectF(strip.rect()).contains(strip.card_rect(25).center())
    picked: list[int] = []
    strip.picked.connect(picked.append)
    QTest.mouseClick(strip, Qt.MouseButton.LeftButton,
                     pos=strip.card_rect(25).center().toPoint())
    assert picked == [25]
    strip.grab()


# --------------------------------------------------------------------------- controls
def test_segments_and_switch_work_from_the_keyboard(qtbot) -> None:
    segments = Segments([("slides", "Slides"), ("list", "List")])
    qtbot.addWidget(segments)
    said: list[str] = []
    segments.changed.connect(said.append)
    segments.choose("list")
    assert segments.current() == "list" and said == []
    QTest.keyClick(segments.buttons["slides"], Qt.Key.Key_Space)
    assert said == ["slides"]
    switch = Switch("Energy saver")
    qtbot.addWidget(switch)
    QTest.keyClick(switch, Qt.Key.Key_Space)
    assert switch.isChecked()
    switch.grab()


# --------------------------------------------------------------------------- screens
def test_the_queue_shows_the_same_choice_as_slides_and_as_a_list(desk, qtbot) -> None:
    ctx, ids = desk
    view = QueueView(ctx)
    qtbot.addWidget(view)
    view.resize(1100, 640)
    view.show()
    view.refresh()
    assert view.model.rowCount() == 3
    view.slides.setCurrentIndex(view.model.index(1, 0))
    view.show_as("list")
    assert [i.row() for i in view.table.selectionModel().selectedRows()] == [1]
    opened: list[int] = []
    view.open_requested.connect(opened.append)
    view.open_button.click()
    assert opened == [view.model.records[1].id] and opened[0] in ids


def test_files_to_import_are_slides_with_their_resolution(desk, qtbot, tmp_path) -> None:
    ctx, _ids = desk
    view = ImportView(ctx)
    qtbot.addWidget(view)
    view.resize(1100, 640)
    view.show()
    assert view.empty.isVisible() and view.listed.isHidden()
    view.add_paths([_scan(tmp_path / "new", "good.png"),
                    _scan(tmp_path / "new", "low.png", dpi=150)])
    assert view.listed.isVisible() and view.dpi_warning.isVisible()
    low = view.slides.slides.parts(view.model.index(1, 0))
    assert low["status"] == "Low resolution" and "150 DPI" in low["small"]
    qtbot.waitUntil(lambda: view.loupe.picture() is not None, timeout=5000)
    view.slides.setCurrentIndex(view.model.index(0, 0))
    view.remove_selected()
    assert [f.path.name for f in view.files] == ["low.png"]
    view.clear_files()
    assert view.loupe.picture() is None and view.empty.isVisible()


def test_search_goes_through_the_places_of_a_word(desk, qtbot) -> None:
    ctx, _ids = desk
    view = SearchView(ctx)
    qtbot.addWidget(view)
    view.resize(1100, 640)
    view.show()
    view.query.setText("philippines")
    view.run_search()
    assert len(view.model.hits) == 3 and view.list.currentIndex().row() == 0
    qtbot.waitUntil(lambda: "Place 1 of 1" in view.place_label.text(), timeout=5000)
    view.step_place(1)  # around the end: still the one place
    assert "Place 1 of 1" in view.place_label.text()
    view.query.setText("ordinance")  # only in the title
    view.run_search()
    qtbot.waitUntil(lambda: view.place_label.text() == view.in_details, timeout=5000)


def test_marking_a_word_checked_keeps_the_zoom_of_the_scan(desk, qtbot) -> None:
    ctx, ids = desk
    review = ReviewEditor(ctx)
    qtbot.addWidget(review)
    review.resize(1200, 680)
    review.show()
    assert review.open_record(ids[0])
    qtbot.waitUntil(lambda: len(review.strip.words) == 1, timeout=3000)
    review.scan.zoom_in()
    scale = review.scan.current_scale()
    review.next_weak()
    review.checked_button.click()
    qtbot.waitUntil(lambda: not review.strip.words, timeout=3000)
    assert review.scan.current_scale() == scale
    assert review.editor.weak_words() == []
    review.close_record()


# --------------------------------------------------------------------------- the trial
def _status(state: LicenceState, days: int) -> LicenceStatus:
    import datetime as dt

    return LicenceStatus(state, dt.date(2026, 12, 16), days, "AAAA-BBBB-CCCC-DDDD")


def test_the_tile_counts_the_trial_down() -> None:
    assert days_tile(_status(LicenceState.TRIAL, 30)) == (30, 30, "trial days left")
    assert days_tile(_status(LicenceState.TRIAL, 1)) == (1, 30, "trial day left")
    assert days_tile(_status(LicenceState.TRIAL_ENDED, 0))[::2] == (0, "trial ended")


def test_the_main_window_shows_the_trial(desk, qtbot) -> None:
    ctx, _ids = desk
    window = MainWindow(ctx)
    window.show()
    assert window.days_tile.isVisible()
    assert (window.days_tile.days, window.days_tile.caption) == (30, "trial days left")
    with qtbot.waitSignal(window.closed, timeout=2000):
        window.close()


# --------------------------------------------------------------------------- audit in words
def test_audit_details_are_in_plain_words() -> None:
    def words(action: str, **details: object) -> str:
        return audit_words.in_words(AuditEntry(1, "2026-12-16T00:00:00+00:00", "ana", action,
                                               "record", "x", details))

    assert words("import", ref_no="A-1", files=2, pages=3, low_dpi_pages=0) \
        == "2 file(s), 3 page(s)"
    assert words("metadata_edit", fields=["title", "office"]) == "title, office"
    assert words("login_failed", reason="password", attempt=2) == "wrong password"
    assert words("export", formats=["docx", "pdf"], final=False) == "Word, PDF, draft"
    assert words("settings_change", workers=1, deskew=True) \
        == "records read at the same time: 1, scan clean-up"
    assert words("approve", ref_no="A-1", status="approved") == ""
    assert words("something_new", odd={"a": 1}) == ""  # from another version: left out


def test_the_clean_up_sample_is_made_up_and_cleaned() -> None:
    before = clean_sample.sample_page()
    after = clean_sample.cleaned(frozenset(clean_sample.STEPS))
    assert before.mean() < 215 < after.mean()      # grey paper becomes white
    assert set(after.ravel().tolist()) == {0, 255}  # black and white


# --------------------------------------------------------------------------- what is let go
def test_a_closed_window_is_freed_with_its_threads(desk, qtbot) -> None:
    ctx, ids = desk
    for _ in range(2):
        window = MainWindow(ctx)
        window.resize(1200, 700)
        window.show()
        for key in window.screens:
            window.go(key)
            QCoreApplication.processEvents()
        window.open_record(ids[0])
        QCoreApplication.processEvents()
        gone = weakref.ref(window)
        native = [window.queue, window.review, window.search, window.admin]
        with qtbot.waitSignal(window.closed, timeout=3000):
            window.close()
        _let_go()
        assert not any(shiboken6.isValid(part) for part in native)
        del native, window
        _let_go()
        assert gone() is None
    assert not [t.name for t in threading.enumerate() if t.name == "previews"]


def test_dialogs_do_not_pile_up(desk, qtbot, monkeypatch) -> None:
    from PySide6.QtWidgets import QDialog

    ctx, ids = desk
    monkeypatch.setattr(QDialog, "exec", lambda _self: 0)  # closed at once, as by Cancel
    review = ReviewEditor(ctx)
    qtbot.addWidget(review)
    review.open_record(ids[0])
    for _ in range(3):
        review.edit_pages()
        review.redacted_copy()
        review.export()
    _let_go()
    assert review.findChildren(QDialog) == []
    assert ctx.services.documents.get_record(ids[0]).status == RecordStatus.NEEDS_REVIEW


def test_paths_with_accents_work_as_slides(desk, qtbot, tmp_path: Path) -> None:
    ctx, _ids = desk
    path = _scan(tmp_path / "Parañaque", "sulat ñ.png")
    with qtbot.waitSignal(ctx.previews.ready, timeout=5000):
        ctx.previews.file_slide(path)
    assert ctx.previews.file_slide(path) is not None


# --------------------------------------------------------------------------- found in review
def test_a_picture_being_read_does_not_stop_a_record_being_read_again(desk, tmp_path) -> None:
    """Windows refuses to replace a file that is open: it is waited for, and a small picture
    has its file open only for a moment."""
    target = tmp_path / "page.png"
    QImage(40, 40, QImage.Format.Format_RGB32).save(str(target))
    handle = open(target, "rb")  # noqa: SIM115 - closed by the timer below
    threading.Timer(0.3, handle.close).start()
    fsutil.atomic_write_bytes(target, b"new")
    assert target.read_bytes() == b"new"
    with pytest.raises(PermissionError), open(target, "rb"):
        before = fsutil.REPLACE_WAIT_S
        try:
            fsutil.REPLACE_WAIT_S = 0.1
            fsutil.atomic_write_bytes(target, b"never")
        finally:
            fsutil.REPLACE_WAIT_S = before
    assert target.read_bytes() == b"new"


def test_a_file_scanned_again_under_the_same_name_is_read_anew(desk, qtbot, tmp_path) -> None:
    ctx, _ids = desk
    view = ImportView(ctx)
    qtbot.addWidget(view)
    view.resize(1100, 640)
    view.show()
    paths = [_scan(tmp_path / "new", n) for n in ("a.png", "b.png")]
    view.add_paths(paths)
    qtbot.waitUntil(lambda: ctx.previews.file_slide(paths[1]) is not None, timeout=5000)
    old = ctx.previews.file_slide(paths[1]).cacheKey()
    view.slides.setCurrentIndex(view.model.index(1, 0))
    view.remove_selected()
    Image.new("L", (1240, 1754), 90).save(paths[1], dpi=(300, 300))
    view.add_paths([paths[1]])
    assert ctx.previews.file_slide(paths[1]) is None  # never the page that was there before
    qtbot.waitUntil(lambda: ctx.previews.file_slide(paths[1]) is not None, timeout=5000)
    new = ctx.previews.file_slide(paths[1])
    assert new.cacheKey() != old and QColor(new.toImage().pixel(5, 5)).lightness() < 120


def test_the_record_looked_at_stays_under_the_glass_when_the_list_changes(desk, qtbot) -> None:
    ctx, ids = desk
    view = QueueView(ctx)
    qtbot.addWidget(view)
    view.resize(1100, 640)
    view.show()
    row = next(n for n, r in enumerate(view.model.records) if r.id == ids[1])
    view._look_at(row, 0.2, 0.8)
    view.refresh()
    assert view.card.record.id == ids[1] and view.card.place_on_slide() == (0.2, 0.8)
    ctx.services.documents.delete_record(ctx.user, ids[0])  # the rows move
    view.refresh()
    assert view.card.record.id == ids[1]
    opened: list[int] = []
    view.open_requested.connect(opened.append)
    view.open_button.click()
    assert opened == [ids[1]]


def test_a_row_clicked_in_the_list_is_where_the_arrow_keys_go_on(desk, qtbot) -> None:
    ctx, _ids = desk
    view = QueueView(ctx)
    qtbot.addWidget(view)
    view.resize(1100, 640)
    view.show()
    view.show_as("list")
    view.table.setCurrentIndex(view.model.index(1, 1))  # a click on its title
    view.views.buttons["slides"].click()
    QTest.keyClick(view.slides, Qt.Key.Key_Right)
    assert view.slides.currentIndex().row() == 2


def test_slides_say_why_a_record_failed_or_came_back(desk, qtbot) -> None:
    ctx, ids = desk
    ctx.services.documents.return_with_note(ctx.user, ids[0], "Check the second date.")
    view = QueueView(ctx)
    qtbot.addWidget(view)
    view.resize(1100, 640)
    view.show()
    row = next(n for n, r in enumerate(view.model.records) if r.id == ids[0])
    assert view.model.index(row, 0).data(Qt.ItemDataRole.ToolTipRole) == "Check the second date."
    view.slides.setCurrentIndex(view.model.index(row, 0))
    assert view.card.note.isVisible() and view.card.note.text() == "Check the second date."


def test_slides_outlive_the_pages_looked_at(desk) -> None:
    ctx, ids = desk
    previews = Previews(ctx.services.documents, max_bytes=100)
    for n in range(6):
        previews._keep(("slide", n, ""), _entry(10))
    for n in range(6):
        previews._keep(("glass", n, "0"), _entry(30))
    kinds = [key[0] for key in previews._kept]
    assert kinds.count("glass") == 3 and kinds.count("slide") >= 1 and ids
    assert previews.bytes_kept() <= 100


def _entry(size: int):
    from app.ui.previews import _Entry

    return _Entry("1", None, True, size)


def test_a_hit_without_its_scan_still_shows_the_words(desk, qtbot) -> None:
    ctx, ids = desk
    docs = ctx.services.documents
    for page in docs.pages(ids[0]):
        for path in (page.display_path, page.source_file):
            target = docs.abs_path(path)
            target.chmod(0o666)
            target.write_bytes(b"damaged")
    record = docs.get_record(ids[0])
    with qtbot.waitSignal(ctx.previews.ready, timeout=5000):
        ctx.previews.find(record, "philippines")
    found = ctx.previews.find(record, "philippines")
    assert found is not None and len(found.places) == 1 and found.strip is None


def test_a_link_dropped_on_import_is_not_a_folder(desk, qtbot) -> None:
    from PySide6.QtCore import QMimeData, QUrl

    ctx, _ids = desk
    view = ImportView(ctx)
    qtbot.addWidget(view)
    data = QMimeData()
    data.setUrls([QUrl("https://example.test/scan.png")])

    class Drop:
        """As much of a drop as the screen looks at."""

        def mimeData(self):
            """The link."""
            return data

        def acceptProposedAction(self) -> None:
            """Nothing to do."""

    view.dropEvent(Drop())
    assert view.files == []


# --------------------------------------------------------------------------- speed
def test_the_list_is_not_read_again_while_nobody_sees_it(desk, qtbot, monkeypatch) -> None:
    ctx, _ids = desk
    window = MainWindow(ctx)
    window.show()
    queue = window.queue
    window.go("queue")
    reads: list[int] = []
    listing = ctx.services.documents.list_records
    monkeypatch.setattr(ctx.services.documents, "list_records",
                        lambda *a, **k: reads.append(1) or listing(*a, **k))
    queue.show_status(RecordStatus.NEEDS_REVIEW)
    assert len(reads) == 1 and len(queue.model.records) == 3  # one reload, not two
    monkeypatch.setattr(window, "isMinimized", lambda: True)
    queue._refresh_if_shown()
    assert len(reads) == 1
    monkeypatch.setattr(window, "isMinimized", lambda: False)
    QCoreApplication.sendEvent(window, QEvent(QEvent.Type.WindowStateChange))
    qtbot.waitUntil(lambda: len(reads) == 2, timeout=2000)
    window._signing_out = True
    with qtbot.waitSignal(window.destroyed, timeout=5000):
        window.close()


def test_the_audit_log_is_filled_quickly_also_the_second_time(desk, qtbot) -> None:
    ctx, _ids = desk
    with ctx.services.db.transaction() as conn:
        for n in range(500):
            write_audit(conn, ctx.user, "export", "record", f"u{n}", {"ref_no": f"R-{n}"})
    tab = AuditTab(ctx)
    qtbot.addWidget(tab)
    tab.show()
    tab.refresh()
    started = time.perf_counter()
    tab.refresh()
    assert tab.table.rowCount() == 500
    assert time.perf_counter() - started < 5  # it was 39 s: every cell measured all columns
