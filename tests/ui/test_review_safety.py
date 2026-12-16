"""Nobody's corrections are lost, nobody approves what they did not see, and a redaction mark
covers what the screen shows as covered."""

from __future__ import annotations

import time

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from app.config import BootstrapConfig
from app.data.models import AuditEntry, RecordStatus
from app.services.document_service import RecordMetadata
from app.services.errors import ConflictError
from app.services.job_manager import JobManager
from app.ui import audit_words, review_editor
from app.ui.checking_view import CheckingTab
from app.ui.common import UiContext, show_dialog
from app.ui.loupe import Loupe
from app.ui.main_window import MainWindow
from app.ui.pages_dialog import PagesDialog
from app.ui.redact_dialog import RedactDialog
from app.ui.review_editor import ReviewEditor
from tests.conftest import make_users
from tests.ui.test_smoke import _scan

pytestmark = pytest.mark.ui
BUTTON = QMessageBox.StandardButton


@pytest.fixture
def desk(fake_services, qtbot, tmp_path, monkeypatch):
    """(context of a reviewer, encoder, two record ids: one page, three pages)."""
    monkeypatch.setattr(BootstrapConfig, "save", lambda _self: None)
    _admin, encoder, reviewer = make_users(fake_services)
    ids = []
    for names in (("one.png",), ("a.png", "b.png", "c.png")):
        files = [_scan(tmp_path / "in", name) for name in names]
        record = fake_services.documents.import_record(encoder, files,
                                                       RecordMetadata(title="Ordinance"))
        fake_services.processing.process_record(record.id)
        ids.append(record.id)
    jobs = JobManager(fake_services.processing, workers=1)
    ctx = UiContext(services=fake_services, user=reviewer, jobs=jobs,
                    config=BootstrapConfig(archive_root=str(fake_services.archive_root)))
    yield ctx, encoder, ids
    ctx.close_previews()
    jobs.shutdown()


@pytest.fixture
def review(desk, qtbot):
    """The Review screen with the first record open."""
    ctx, _encoder, ids = desk
    view = ReviewEditor(ctx)
    qtbot.addWidget(view)
    view.resize(1200, 680)
    view.show()
    assert view.open_record(ids[0])
    return view


def _correct(review: ReviewEditor, text: str = "Katunayan") -> None:
    review.next_weak()
    QTest.keyClicks(review.editor, text)


def _answer(monkeypatch, button) -> list[str]:
    """Answer every question with ``button``; returns the titles asked."""
    asked: list[str] = []

    def question(_parent, title, *_args, **_kwargs):
        asked.append(title)
        return button

    monkeypatch.setattr(QMessageBox, "question", staticmethod(question))
    return asked


def _told(monkeypatch) -> list[str]:
    """The codes of the errors shown."""
    codes: list[str] = []
    monkeypatch.setattr(review_editor, "show_error", lambda _parent, exc: codes.append(exc.code))
    return codes


# --------------------------------------------------------------------------- corrections
def test_opening_the_open_record_again_keeps_what_was_typed(desk, review) -> None:
    _ctx, _encoder, ids = desk
    _correct(review)
    assert review.open_record(ids[0])
    assert "Katunayan" in review.editor.toPlainText() and review.editor.is_dirty()


def test_a_refused_detail_keeps_text_and_details(desk, review, monkeypatch) -> None:
    ctx, _encoder, ids = desk
    taken = ctx.services.documents.get_record(ids[1]).ref_no
    _correct(review)
    review.details.ref_no.setText(taken)
    codes = _told(monkeypatch)
    review.save_details()
    assert codes == ["ref_no_taken"]
    assert "Katunayan" in review.editor.toPlainText() and review.details.ref_no.text() == taken


def test_discard_shows_the_stored_text_again(desk, review, monkeypatch) -> None:
    _ctx, _encoder, _ids = desk
    _correct(review)
    review.details.title.setText("Another title")
    asked = _answer(monkeypatch, BUTTON.Discard)
    assert review.maybe_save()
    assert len(asked) == 1 and "Katibayan" in review.editor.toPlainText()
    assert review.details.title.text() == "Ordinance" and not review.has_unsaved()


def test_save_also_keeps_the_details(desk, review) -> None:
    ctx, _encoder, ids = desk
    review.details.title.setText("Ordinance on markets")
    assert review.has_unsaved()
    review.save_button.click()
    assert ctx.services.documents.get_record(ids[0]).title == "Ordinance on markets"
    assert not review.has_unsaved()


def test_typed_details_outlive_a_reading_in_the_background(desk, review) -> None:
    review.details.office.setCurrentText("Treasurer")
    review.reload()  # as after automatic correction
    assert review.details.office.currentText() == "Treasurer"


def test_locking_saves_without_a_word(desk, review, monkeypatch) -> None:
    ctx, _encoder, ids = desk
    codes = _told(monkeypatch)
    _correct(review)
    review.details.ref_no.setText("")  # cannot be saved
    review.autosave()
    assert codes == [] and review.details.ref_no.text() == ""
    text = ctx.services.documents.current_version(ids[0]).content.plain_text()
    assert "Katunayan" in text


def test_undo_and_redo_of_a_corrected_word(review) -> None:
    editor = review.editor
    before = editor.toPlainText()
    QTest.keyClicks(editor, "X ")
    _correct(review)
    after = editor.toPlainText()
    for _ in range(8):
        editor.undo()
    assert editor.toPlainText() == before and editor.weak_count() == 1
    for _ in range(8):
        editor.redo()
    assert editor.toPlainText() == after and editor.weak_count() == 0
    for _ in range(8):
        editor.undo()
    _correct(review, "Sertipiko")  # correcting again after undoing drops the mark as ever
    assert "Sertipiko" in editor.toPlainText() and editor.weak_count() == 0


# --------------------------------------------------------------------------- approving
@pytest.mark.parametrize("action", ["approve", "submit", "return_record", "export"])
def test_a_text_not_seen_is_not_passed_on(desk, review, monkeypatch, action) -> None:
    ctx, encoder, ids = desk
    docs = ctx.services.documents
    version = docs.current_version(ids[0])
    version.content.blocks[0].runs[0].text = "Changed elsewhere"
    docs.save_draft(encoder, ids[0], version.content, version.version_no)
    codes = _told(monkeypatch)
    monkeypatch.setattr(review_editor, "confirm", lambda *_a: True)
    monkeypatch.setattr(review_editor.NoteDialog, "text", lambda _self: "Check the date")
    monkeypatch.setattr(QDialog, "exec", lambda _self: QDialog.DialogCode.Accepted)
    getattr(review, action)()
    assert codes == ["newer_text"]
    assert docs.get_record(ids[0]).status == RecordStatus.NEEDS_REVIEW
    assert "Changed elsewhere" in review.editor.toPlainText()  # the newer text is shown


def test_the_service_compares_the_version_shown(desk) -> None:
    ctx, _encoder, ids = desk
    docs = ctx.services.documents
    with pytest.raises(ConflictError):
        docs.approve(ctx.user, ids[0], version_no=99)
    shown = docs.current_version(ids[0]).version_no
    assert docs.approve(ctx.user, ids[0], version_no=shown).status == RecordStatus.APPROVED


# --------------------------------------------------------------------------- one word, everywhere
def test_a_page_chosen_by_hand_takes_the_text_with_it(desk, review) -> None:
    _ctx, _encoder, ids = desk
    review.open_record(ids[1])
    review.next_weak()
    assert review.editor.ref_at_cursor() == "0:4"
    review.page_box.setCurrentIndex(1)
    assert review.editor.ref_at_cursor() == "1:4" and review.strip._chosen == 4
    review.mark_checked()
    assert [ref for ref, _text in review.editor.weak_words()] == ["0:4", "2:4"]
    review.next_weak()
    assert review.current_page == 2 and review.page_box.currentIndex() == 2


# --------------------------------------------------------------------------- redaction
def _redact(ctx, record_id: int, qtbot) -> RedactDialog:
    dialog = RedactDialog(ctx, ctx.services.documents.get_record(record_id))
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_the_loupe_shows_exactly_what_a_mark_covers(qtbot) -> None:
    loupe = Loupe(240)
    qtbot.addWidget(loupe)
    page = QPixmap(1000, 800)
    page.fill(QColor("white"))
    loupe.set_picture(page, 0.25)  # a wide box makes the page small under the glass
    loupe.set_cover(QRectF(400, 380, 200, 40))
    loupe.look_at(500, 400)
    picture = loupe.grab().toImage()
    ratio = picture.devicePixelRatio()
    row = [QColor(picture.pixel(round(x * ratio), round(120 * ratio))).lightness()
           for x in range(60, 180)]
    dark = np.flatnonzero(np.array(row) < 200) + 60
    assert abs(dark.min() - 95) <= 1 and abs(dark.max() - 144) <= 1  # 50 px wide, no more


def test_taking_a_mark_off_stays_on_the_page(desk, qtbot) -> None:
    ctx, _encoder, ids = desk
    dialog = _redact(ctx, ids[1], qtbot)
    dialog._toggle_word(0)
    dialog._toggle_word(1)
    dialog.page_box.setCurrentIndex(2)
    dialog._toggle_word(3)
    dialog._toggle_word(3)
    assert dialog.page_box.currentIndex() == 2 and len(dialog.marks()) == 2
    assert dialog._chosen() is None and dialog.loupe.picture() is None
    dialog.changed = False


def test_unsaved_marks_are_asked_about(desk, qtbot, monkeypatch) -> None:
    ctx, _encoder, ids = desk
    service = ctx.services.redactions
    dialog = _redact(ctx, ids[0], qtbot)
    dialog._toggle_word(0)
    asked = _answer(monkeypatch, BUTTON.Cancel)
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert len(asked) == 1 and dialog.isVisible() and service.marks(ids[0]) == []
    _answer(monkeypatch, BUTTON.Save)
    dialog.close()
    assert not dialog.isVisible() and len(service.marks(ids[0])) == 1


# --------------------------------------------------------------------------- pages
def test_the_loupe_follows_the_page_the_buttons_act_on(desk, qtbot) -> None:
    ctx, _encoder, ids = desk
    dialog = PagesDialog(ctx, ctx.services.documents.get_record(ids[1]))
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.load()
    dialog.list.setCurrentRow(1)
    dialog.move(1)
    assert dialog.page_label.text() == "Page 3" and dialog.list.currentRow() == 2
    assert [dialog.list.row(i) for i in dialog._selected()] == [2]
    dialog._look_at(0, 0.5, 0.5)  # the pointer passes over another page ...
    assert dialog.page_label.text() == "Page 1"
    dialog.list.left.emit()       # ... on its way to a button
    assert dialog.page_label.text() == "Page 3"


# --------------------------------------------------------------------------- locked
def test_open_windows_cannot_be_seen_while_locked(desk, qtbot) -> None:
    ctx, _encoder, ids = desk
    window = MainWindow(ctx)
    window.show()
    window.open_record(ids[0])
    seen: list[float] = []

    def lock() -> None:
        dialog = next(w for w in QApplication.topLevelWidgets() if isinstance(w, RedactDialog))
        window.lock_session()
        seen.append(dialog.windowOpacity())
        window._lock_dialog.user = ctx.user
        window._lock_dialog.accept()
        QCoreApplication.processEvents()
        seen.append(dialog.windowOpacity())
        dialog.reject()

    QTimer.singleShot(200, lock)
    dialog = RedactDialog(ctx, ctx.services.documents.get_record(ids[0]), window)
    dialog.setModal(True)
    dialog.show()
    qtbot.waitUntil(lambda: len(seen) == 2 and not dialog.isVisible(), timeout=5000)
    assert seen == [0.0, 1.0]
    dialog.deleteLater()
    with qtbot.waitSignal(window.closed, timeout=2000):
        window.close()


def test_a_dialog_deleted_while_open_is_no_error(qtbot, monkeypatch) -> None:
    import shiboken6

    dialog = QDialog()

    def gone(self) -> int:
        shiboken6.delete(self)
        return 0

    monkeypatch.setattr(QDialog, "exec", gone)
    assert show_dialog(dialog) == 0


# --------------------------------------------------------------------------- administrator
def test_audit_words_for_redaction_and_settings() -> None:
    def words(action: str, **details: object) -> str:
        return audit_words.in_words(AuditEntry(1, "2026-12-16T00:00:00+00:00", "ana", action,
                                               "record", "x", details))

    assert words("export", formats=["redacted_docx", "redacted_pdf"], redacted=2, final=True) \
        == "Word, PDF, redacted copy"
    assert words("settings_change", energy_saver=True, auto_correct=False, workers=1,
                 office_words={"count": 3}) \
        == "energy saver: on, automatic correction: off, records read at the same time: 1, " \
           "office word list"


def test_a_change_makes_the_checking_report_again(desk, qtbot, monkeypatch) -> None:
    ctx, _encoder, _ids = desk
    tab = CheckingTab(ctx)
    qtbot.addWidget(tab)
    made: list[int] = []
    monkeypatch.setattr(tab, "refresh", lambda: made.append(1))
    tab.report, tab._made_at = object(), time.monotonic()
    tab.open()
    assert made == []  # still fresh
    tab.out_of_date()
    tab.open()
    assert made == [1]
