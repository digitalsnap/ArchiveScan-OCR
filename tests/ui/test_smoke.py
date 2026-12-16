"""pytest-qt smoke tests: every screen builds, and import -> review -> approve -> export works."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from docx import Document
from PIL import Image, ImageDraw
from PySide6.QtCore import QEvent
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton

from app.config import AiPack, BootstrapConfig, find_ai_pack
from app.data.models import AiState, RecordStatus, Role
from app.engine import fontfit
from app.engine.correct.lexicon import Lexicon
from app.engine.correct.model_helper import ModelHelper
from app.engine.exporters import doc_converter
from app.services.audit import list_audit
from app.services.auth_service import IDLE_TIMEOUT
from app.services.correction import CorrectionService, speed_test
from app.services.document_service import RecordMetadata
from app.services.job_manager import JobManager
from app.sysinfo import GIB, Memory
from app.ui.admin_view import SystemTab
from app.ui.checking_view import CheckingTab
from app.ui.common import UiContext
from app.ui.dialogs import ChangePasswordDialog, ExportDialog, FirstRunDialog, LoginDialog
from app.ui.import_view import ImportView
from app.ui.main_window import MainWindow
from app.ui.review_editor import ReviewEditor
from app.ui.search_view import SearchView
from app.ui.settings_view import SettingsView
from tests import fakes
from tests.conftest import make_users

pytestmark = pytest.mark.ui
ROOT = Path(__file__).resolve().parents[2]


def _scan(folder: Path, name: str, dpi: int = 300) -> Path:
    """A small synthetic page (the FakeEngine supplies the words)."""
    folder.mkdir(parents=True, exist_ok=True)
    image = Image.new("L", (1240, 1754), 255)
    draw = ImageDraw.Draw(image)
    for row in range(12):
        draw.rectangle((120, 120 + row * 60, 900 - (row % 3) * 120, 150 + row * 60), fill=0)
    path = folder / name
    image.save(path, dpi=(dpi, dpi))
    return path


@pytest.fixture
def session(fake_services, qtbot):
    """(services, jobs, users, context factory) on a fresh archive with the FakeEngine."""
    admin, encoder, reviewer = make_users(fake_services)
    jobs = JobManager(fake_services.processing, workers=1)
    config = BootstrapConfig(archive_root=str(fake_services.archive_root))

    def context(user) -> UiContext:
        return UiContext(services=fake_services, user=user, jobs=jobs, config=config)

    yield fake_services, jobs, {"admin": admin, "encoder": encoder, "reviewer": reviewer}, context
    jobs.shutdown()


def _read_record(services, tmp_path: Path, user, name: str = "page.png") -> int:
    record = services.documents.import_record(user, [_scan(tmp_path / "in", name)],
                                              RecordMetadata(ref_no=f"ORD-{name[:4]}",
                                                             title="Ordinance on markets"))
    assert services.processing.process_record(record.id) == RecordStatus.NEEDS_REVIEW
    return record.id


# --------------------------------------------------------------------------- main window
@pytest.mark.parametrize(("role", "expected"), [
    ("admin", ["import", "queue", "search", "review", "admin", "settings"]),
    ("reviewer", ["import", "queue", "search", "review"]),
    ("encoder", ["import", "queue", "search", "review"]),
])
def test_navigation_depends_on_role(session, qtbot, role, expected) -> None:
    _services, _jobs, users, context = session
    window = MainWindow(context(users[role]))
    qtbot.addWidget(window)
    assert list(window.screens) == expected
    assert window.current_key() == "queue"
    window.go("search")
    assert window.stack.currentWidget() is window.search


def test_sign_out_and_close_emit_signals(session, qtbot, monkeypatch) -> None:
    services, _jobs, users, context = session
    window = MainWindow(context(users["encoder"]))
    with qtbot.waitSignal(window.signed_out, timeout=2000):
        window.sign_out()
    window = MainWindow(context(users["encoder"]))
    with qtbot.waitSignal(window.closed, timeout=2000):
        window.close()
    actions = [e.action for e in list_audit(services.db, username="encoder1")]
    assert actions.count("logout") == 2


def test_idle_timeout_locks_and_unlocks(session, qtbot) -> None:
    services, _jobs, users, context = session
    window = MainWindow(context(users["encoder"]))  # closed below; Qt deletes it on close
    window.show()
    assert not window.check_idle()
    later = dt.datetime.now(dt.UTC) + IDLE_TIMEOUT + dt.timedelta(seconds=5)
    assert window.check_idle(later)
    dialog = window._lock_dialog
    assert isinstance(dialog, LoginDialog)
    assert window.centralWidget().isHidden()
    assert dialog.username.isReadOnly() and dialog.username.text() == "encoder1"
    dialog.password.setText("wrong-password")
    dialog.try_sign_in()
    assert dialog.isVisible() and not dialog.error.isHidden()
    dialog.password.setText("Encoder#2024")
    dialog.try_sign_in()
    assert window._lock_dialog is None
    assert not window.centralWidget().isHidden()
    actions = [e.action for e in list_audit(services.db, username="encoder1")]
    assert "idle_lock" in actions
    with qtbot.waitSignal(window.closed, timeout=2000):  # as the program does: Qt deletes it
        window.close()


# --------------------------------------------------------------------------- dialogs
def test_first_run_creates_administrator(make_services, qtbot) -> None:
    from tests.fakes import FakeEngine

    services = make_services(FakeEngine, name="fresh")
    dialog = FirstRunDialog(services.auth, str(services.archive_root))
    qtbot.addWidget(dialog)
    dialog.full_name.setText("Records Officer")
    dialog.password.setText("Admin#2024pass")
    dialog.confirm.setText("Different#2024")
    dialog.create()
    assert not dialog.error.isHidden() and not services.auth.has_users()
    dialog.confirm.setText("Admin#2024pass")
    dialog.create()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.user is not None and dialog.user.role == Role.ADMIN


def test_login_reports_remaining_attempts(session, qtbot) -> None:
    services, *_ = session
    dialog = LoginDialog(services.auth)
    qtbot.addWidget(dialog)
    dialog.username.setText("reviewer1")
    dialog.password.setText("nope-nope")
    dialog.try_sign_in()
    assert "4" in dialog.error.text()
    dialog.password.setText("Reviewer#2024")
    dialog.try_sign_in()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.user.username == "reviewer1"


# --------------------------------------------------------------------------- import and queue
def test_import_warns_about_low_dpi_and_starts_reading(session, qtbot, tmp_path) -> None:
    services, jobs, users, context = session
    view = ImportView(context(users["encoder"]))
    qtbot.addWidget(view)
    good = _scan(tmp_path / "in", "good.png", dpi=300)
    low = _scan(tmp_path / "in", "low.png", dpi=150)
    view.add_paths([good, low, good])  # duplicates are ignored
    assert view.model.rowCount() == 2
    assert not view.dpi_warning.isHidden()
    view.each_record.setChecked(True)
    view.form.ref_no.setText("RES-2024-07")
    with qtbot.waitSignal(view.imported, timeout=5000) as signal:
        view.do_import()
    ids = signal.args[0]
    assert len(ids) == 2 and view.model.rowCount() == 0
    assert jobs.wait(60000)
    qtbot.waitUntil(lambda: not jobs.is_busy(), timeout=60000)
    statuses = {services.documents.get_record(i).ref_no: services.documents.get_record(i).status
                for i in ids}
    assert statuses == {"RES-2024-07-1": RecordStatus.NEEDS_REVIEW,
                        "RES-2024-07-2": RecordStatus.NEEDS_REVIEW}
    assert sum(p.low_dpi for i in ids for p in services.documents.pages(i)) == 1


def test_import_adds_pdfs_and_names_files_it_cannot_open(session, qtbot, tmp_path,
                                                         monkeypatch) -> None:
    _services, _jobs, users, context = session
    view = ImportView(context(users["encoder"]))
    qtbot.addWidget(view)
    folder = tmp_path / "in"
    good = _scan(folder, "page.png")
    pdf = folder / "two pages.pdf"
    page = Image.open(good).convert("RGB")
    page.save(pdf, save_all=True, append_images=[page], resolution=300)
    broken = folder / "protected.pdf"
    broken.write_bytes(b"not really a pdf")
    warnings: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda _parent, _title, text: warnings.append(text)))

    view.add_paths([pdf, broken])
    assert [info.path.name for info in view.files] == ["two pages.pdf"]
    assert view.files[0].pages == 2
    assert len(warnings) == 1 and "protected.pdf" in warnings[0]

    # Anything unexpected (0.2.0: a missing DLL) is shown too, never swallowed.
    def broken_reader(_path):
        raise ImportError("DLL load failed")

    monkeypatch.setattr("app.engine.imageio.scan_info", broken_reader)
    view.add_paths([good])
    assert len(view.files) == 1
    assert len(warnings) == 2 and warnings[1].startswith("page.png: ")


def test_add_files_button_offers_pdf(session, qtbot, tmp_path, monkeypatch) -> None:
    _services, _jobs, users, context = session
    view = ImportView(context(users["encoder"]))
    qtbot.addWidget(view)
    pdf = tmp_path / "scan.pdf"
    Image.new("RGB", (850, 1100), "white").save(pdf, resolution=100)
    asked: list[str] = []

    def pick(_parent, _caption, _folder, filter_):
        asked.append(filter_)
        return [str(pdf)], filter_

    monkeypatch.setattr("app.ui.import_view.QFileDialog.getOpenFileNames", staticmethod(pick))
    button = next(b for b in view.findChildren(QPushButton) if b.text().startswith("Add files"))
    button.click()
    assert "*.pdf" in asked[0]
    assert [info.path.name for info in view.files] == ["scan.pdf"]


def test_queue_lists_and_filters_records(session, qtbot, tmp_path) -> None:
    services, _jobs, users, context = session
    _read_record(services, tmp_path, users["encoder"])
    failed = services.documents.import_record(users["encoder"], [_scan(tmp_path / "in", "x.png")],
                                              RecordMetadata(title="Waiting"))
    window = MainWindow(context(users["admin"]))
    qtbot.addWidget(window)
    queue = window.queue
    queue.refresh()
    assert queue.model.rowCount() == 2
    queue.show_status(RecordStatus.NEEDS_REVIEW)
    assert queue.model.rowCount() == 1
    assert queue.model.records[0].title == "Ordinance on markets"
    queue.show_status(None)
    progress_col = queue.model.COLUMNS.index("progress")
    row = next(n for n, r in enumerate(queue.model.records) if r.id == failed.id)
    assert queue.model.data(queue.model.index(row, progress_col)) == "waiting"


# --------------------------------------------------------------------------- review
def test_review_edit_approve_and_export(session, qtbot, tmp_path, monkeypatch) -> None:
    services, _jobs, users, context = session
    record_id = _read_record(services, tmp_path, users["encoder"])

    encoder_view = ReviewEditor(context(users["encoder"]))
    qtbot.addWidget(encoder_view)
    assert encoder_view.open_record(record_id)
    assert "Republic of the Philippines" in encoder_view.editor.toPlainText()
    assert encoder_view.editor.weak_count() == 1
    assert not encoder_view.approve_button.isEnabled()
    encoder_view._on_scan_word(4)  # click "Katibayan" on the scan
    assert encoder_view.editor.textCursor().selectedText() == "Katibayan"
    encoder_view.editor.textCursor().insertText("KATIBAYAN")
    assert encoder_view.editor.is_dirty()
    encoder_view.submit()
    record = services.documents.get_record(record_id)
    assert record.submitted_at and services.documents.current_version(record_id).version_no == 2
    assert not encoder_view.editor.is_dirty()

    reviewer_view = ReviewEditor(context(users["reviewer"]))
    qtbot.addWidget(reviewer_view)
    reviewer_view.open_record(record_id)
    assert reviewer_view.editor.weak_count() == 0
    reviewer_view.approve()
    assert services.documents.get_record(record_id).status == RecordStatus.APPROVED
    assert reviewer_view.editor.isReadOnly()

    monkeypatch.setattr(ExportDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    reviewer_view.export()  # as the Export window comes: a mirror copy, Word and PDF
    record = services.documents.get_record(record_id)
    assert record.status == RecordStatus.ARCHIVED
    docx = services.exports.output_dir(record) / "ORD-page.docx"
    manifest = json.loads((docx.parent / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["layout"] == "mirror" and (docx.parent / "ORD-page.pdf").is_file()

    monkeypatch.setattr(ExportDialog, "layout", lambda self: "flowing")  # chosen instead
    monkeypatch.setattr(ExportDialog, "formats", lambda self: ("docx",))
    reviewer_view.export()
    text = "\n".join(p.text for p in Document(str(docx)).paragraphs)
    assert "KATIBAYAN" in text

    def fake_doc(_docx: Path, out: Path) -> Path:
        out.write_bytes(b"doc")
        return out

    # .doc goes through the wait window; Word itself is tested in tests/unit/test_exporters.py
    monkeypatch.setattr(doc_converter, "available", lambda: True)
    monkeypatch.setattr(doc_converter, "convert_docx_to_doc", fake_doc)
    monkeypatch.setattr(ExportDialog, "formats", lambda self: ("docx", "doc"))
    reviewer_view.export()
    assert (docx.parent / "ORD-page.doc").read_bytes() == b"doc"

    # so does a mirror copy (the page picture with the text laid over it)
    monkeypatch.setattr(ExportDialog, "formats", lambda self: ("docx",))
    monkeypatch.setattr(ExportDialog, "layout", lambda self: "mirror")
    reviewer_view.export()
    manifest = json.loads((docx.parent / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["layout"] == "mirror"


def test_review_times_checking_for_the_report(session, qtbot, tmp_path) -> None:
    services, _jobs, users, context = session
    record_id = _read_record(services, tmp_path, users["encoder"])

    encoder_view = ReviewEditor(context(users["encoder"]))
    qtbot.addWidget(encoder_view)
    encoder_view.open_record(record_id)
    for moment in (0, 30, 60, 400, 410):  # a 340 s pause is left out
        encoder_view.note_activity(moment)
    encoder_view._on_scan_word(4)  # "Katibayan", corrected
    encoder_view.editor.textCursor().insertText("KATIBAYAN")
    encoder_view.submit()  # the sitting ends: 70 s kept

    reviewer_view = ReviewEditor(context(users["reviewer"]))
    qtbot.addWidget(reviewer_view)
    reviewer_view.open_record(record_id)
    reviewer_view.note_activity(0)
    reviewer_view.pause_timing()  # the screen locked
    reviewer_view.note_activity(500)
    reviewer_view.note_activity(510)
    reviewer_view.approve()  # 10 s kept
    reviewer_view.note_activity(600)  # approved: looking at it is not checking
    reviewer_view.note_activity(610)
    reviewer_view.close_record()
    with services.db.read() as conn:
        seconds = [r[0] for r in conn.execute("SELECT seconds FROM checking_sessions"
                                              " ORDER BY id")]
    assert seconds == [70.0, 10.0]

    tab = CheckingTab(context(users["admin"]))
    qtbot.addWidget(tab)
    tab.period.setCurrentIndex(1)  # all approved records
    tab.refresh()
    assert tab.values["records"].text() == "1" and tab.values["pages"].text() == "1"
    assert tab.values["minutes"].text() == "1.3"  # 80 s on one page
    assert tab.values["time"].text() == "1 min"
    assert tab.table.rowCount() == 1 and tab.table.item(0, 0).text() == "(kind not given)"
    assert tab.values["people"].text() == "20.0"  # 1 of 5 words read
    assert "Minutes per page\t1.3" in tab.figures_text()
    tab.copy()
    assert QGuiApplication.clipboard().text() == tab.figures_text()


def test_main_window_times_review_and_pauses_in_other_programs(session, qtbot,
                                                               tmp_path) -> None:
    services, _jobs, users, context = session
    record_id = _read_record(services, tmp_path, users["encoder"])
    window = MainWindow(context(users["encoder"]))
    window.show()
    app = QApplication.instance()
    window.eventFilter(window, QEvent(QEvent.Type.MouseButtonPress))  # on the Work queue
    assert window.review._checking_record is None
    window.open_record(record_id)
    assert window.current_key() == "review"
    window.eventFilter(window, QEvent(QEvent.Type.MouseButtonPress))
    assert window.review._checking_record == record_id
    window.eventFilter(app, QEvent(QEvent.Type.ApplicationDeactivate))  # another program
    assert window.review._checking._last is None
    later = dt.datetime.now(dt.UTC) + IDLE_TIMEOUT + dt.timedelta(seconds=5)
    assert window.check_idle(later)  # locking keeps the time and ends the sitting
    assert window.review._checking_record is None
    window._lock_dialog.password.setText("Encoder#2024")
    window._lock_dialog.try_sign_in()
    with qtbot.waitSignal(window.closed, timeout=2000):
        window.close()


def test_export_dialog_offers_a_mirror_copy_when_it_can(qtbot) -> None:
    dialog = ExportDialog({"doc": False}, final=False, can_mirror=False)
    qtbot.addWidget(dialog)
    assert dialog.layout() == "flowing" and not dialog.mirror.isEnabled()
    assert not dialog.pdf.isEnabled() and "pdf" not in dialog.formats()
    dialog = ExportDialog({"doc": False}, final=True)
    qtbot.addWidget(dialog)
    assert dialog.mirror.isChecked()  # the mirror copy unless someone chooses otherwise
    assert dialog.layout() == "mirror" and dialog.formats() == ("docx", "pdf")
    dialog.pdf.setChecked(False)  # a mirror copy comes as a PDF too, unless unticked
    assert dialog.formats() == ("docx",)
    dialog.flowing.setChecked(True)
    assert not dialog.pdf.isEnabled() and dialog.formats() == ("docx",)
    dialog.mirror.setChecked(True)
    assert dialog.formats() == ("docx", "pdf")


@pytest.mark.skipif("Arial" not in fontfit.installed(), reason="Windows fonts not installed")
def test_review_shows_the_mirror_copy_on_its_own_tab(session, qtbot, tmp_path) -> None:
    services, _jobs, users, context = session
    record_id = _read_record(services, tmp_path, users["encoder"])
    view = ReviewEditor(context(users["encoder"]))
    qtbot.addWidget(view)
    view.open_record(record_id)
    assert view.text_tabs.currentWidget() is view.editor  # the text comes first
    assert view.mirror_view._pixmap is None               # nothing made until asked

    view.text_tabs.setCurrentWidget(view.mirror_side)     # made in the background
    qtbot.waitUntil(lambda: view.mirror_view._pixmap is not None, timeout=20000)
    shown = view.mirror_view._pixmap.pixmap()
    assert (shown.width(), shown.height()) == (view.scan._pixmap.pixmap().width(),
                                               view.scan._pixmap.pixmap().height())
    first = view._mirror_key
    view.text_tabs.setCurrentWidget(view.editor)          # back and forth: nothing changed,
    view.text_tabs.setCurrentWidget(view.mirror_side)     # so nothing is made again
    assert view._mirror_key == first and not view._mirror_busy

    katibayan = next(i for i, w in enumerate(view.words[0]) if w.text == "Katibayan")
    view.mirror_view.word_clicked.emit(katibayan)         # a word clicked on the mirror ...
    assert view.text_tabs.currentWidget() is view.editor  # ... is shown in the text to fix
    assert view.editor.textCursor().selectedText() == "Katibayan"
    view.editor.textCursor().insertText("KATIBAYAN")      # an edit, not saved yet
    view.text_tabs.setCurrentWidget(view.mirror_side)     # the mirror is made again
    assert view._mirror_key != first
    qtbot.waitUntil(lambda: not view._mirror_busy and view.mirror_view._pixmap is not None,
                    timeout=20000)

    view.text_tabs.setCurrentWidget(view.editor)
    view.next_weak()                                      # F3 always works on the text
    assert view.text_tabs.currentWidget() is view.editor


def test_return_with_note_shows_banner(session, qtbot, tmp_path, monkeypatch) -> None:
    services, _jobs, users, context = session
    record_id = _read_record(services, tmp_path, users["encoder"])
    services.documents.return_with_note(users["reviewer"], record_id, "Check the date.")
    view = ReviewEditor(context(users["encoder"]))
    qtbot.addWidget(view)
    view.open_record(record_id)
    assert "Check the date." in view.banner.text() and not view.banner.isHidden()
    assert view.save_button.isEnabled() and view.submit_button.isEnabled()


def test_review_shows_automatic_changes(session, qtbot, tmp_path, monkeypatch) -> None:
    services, _jobs, users, context = session
    monkeypatch.setattr(fakes, "FAKE_TEXT", [*fakes.FAKE_TEXT[:-1], ("Katibayau", 52.0)])
    record_id = _read_record(services, tmp_path, users["encoder"])
    window = MainWindow(context(users["reviewer"]))
    qtbot.addWidget(window)
    window.open_record(record_id)
    view = window.review
    assert "Automatic correction will check this record soon" in view.banner.text()
    assert view.changes_bar.isHidden()

    correction = CorrectionService(services.db, services.documents, lexicon_factory=lambda:
                                   Lexicon(["Republic", "of", "the", "Philippines", "Katibayan"]))
    record = correction.claim_next()
    assert record is not None and correction.run(record) == AiState.DONE
    window._on_correction_finished(record_id, "done")  # the open, unchanged record reloads
    assert "sent for approval" in view.banner.text()
    assert not view.changes_bar.isHidden()
    assert view.changes_label.text() == "1 word(s) changed automatically"
    view.next_change()
    assert view.editor.textCursor().selectedText() == "Katibayan"
    assert "Katibayau" in view.editor.textCursor().charFormat().toolTip()
    assert view.approve_button.isEnabled()


def test_word_click_in_text_highlights_scan(session, qtbot, tmp_path) -> None:
    services, _jobs, users, context = session
    record_id = _read_record(services, tmp_path, users["encoder"])
    view = ReviewEditor(context(users["encoder"]))
    qtbot.addWidget(view)
    view.open_record(record_id)
    assert view.scan._pixmap is not None
    view._on_text_word("0:3")
    assert view.scan._highlight is not None


# --------------------------------------------------------------------------- search, admin
def test_search_finds_and_opens_record(session, qtbot, tmp_path) -> None:
    services, _jobs, users, context = session
    record_id = _read_record(services, tmp_path, users["encoder"])
    view = SearchView(context(users["encoder"]))
    qtbot.addWidget(view)
    view.query.setText("philip")
    view.run_search()
    assert view.model.rowCount() == 1
    with qtbot.waitSignal(view.open_requested, timeout=1000) as signal:
        view._open_index(view.model.index(0, 0))
    assert signal.args == [record_id]
    view.query.setText("zzzz")
    view.run_search()
    assert view.model.rowCount() == 0


def test_admin_screen_lists_users_and_audit(session, qtbot, monkeypatch) -> None:
    services, _jobs, users, context = session
    window = MainWindow(context(users["admin"]))
    qtbot.addWidget(window)
    window.go("admin")
    admin = window.admin
    assert admin.users.table.rowCount() == 3
    admin.users.table.selectRow(next(n for n, u in enumerate(admin.users.users)
                                     if u.username == "encoder1"))
    monkeypatch.setattr("app.ui.admin_view.confirm", lambda *a: True)
    admin.users.toggle_active()
    assert not services.auth.get_user(users["encoder"].id).active
    admin.tabs.setCurrentWidget(admin.audit)
    assert admin.audit.table.rowCount() >= 4
    admin.tabs.setCurrentWidget(admin.system)
    assert "fake" in admin.system.labels["engine"].text()
    assert "GB in total" in admin.system.labels["memory"].text()


def test_system_tab_explains_the_language_model(session, qtbot, monkeypatch,
                                                tmp_path) -> None:
    services, jobs, users, context = session
    monkeypatch.setattr(jobs.gate, "pack_finder", lambda: None)
    monkeypatch.setattr(jobs.gate, "memory", lambda: Memory(8 * GIB, 5 * GIB))
    view = SystemTab(context(users["admin"]))
    qtbot.addWidget(view)
    assert view.labels["correction"].text() == ""  # looked up when the tab is opened
    view.refresh()
    text = view.labels["correction"].text()
    assert text.startswith("On, using the word lists only.") and "not installed" in text
    assert not view.speed_button.isEnabled()

    services.settings.save(users["admin"], dataclasses.replace(services.settings.load(),
                                                               auto_correct=False))
    view.refresh()
    assert view.labels["correction"].text().startswith("Switched off in Settings.")

    pack = AiPack(tmp_path, tmp_path / "model.gguf")  # the fake helper answers instead
    monkeypatch.setattr(jobs.gate, "pack_finder", lambda: pack)

    def fake_helper(runtime, model, threads):
        return ModelHelper(runtime, model, threads, command=lambda *_: (
            [sys.executable, "-m", "tests.fake_model_helper", "last"], ROOT))

    monkeypatch.setattr("app.ui.admin_view.speed_test",
                        lambda pack, threads: speed_test(pack, threads, fake_helper))
    shown: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda _p, _t, text: shown.append(text))
    view.refresh()
    assert view.speed_button.isEnabled()
    view.test_model_speed()
    assert shown and shown[-1].startswith("Started in ")


def test_settings_save_applies_energy_saver(session, qtbot) -> None:
    services, jobs, users, context = session
    view = SettingsView(context(users["admin"]))
    qtbot.addWidget(view)
    view.energy_saver.setChecked(True)
    view.threshold.setValue(65)
    view.toggles["deskew"].setChecked(False)
    with qtbot.waitSignal(view.status_message, timeout=1000):
        assert view.save()
    saved = services.settings.load()
    assert (saved.energy_saver, saved.confidence_threshold, saved.deskew) == (True, 65, False)
    assert jobs.workers == 1


def test_settings_switch_automatic_correction(session, qtbot) -> None:
    services, _jobs, users, context = session
    view = SettingsView(context(users["admin"]))
    qtbot.addWidget(view)
    assert view.auto_correct.isChecked() and view.ai_model.isChecked()
    assert view.ai_cores.text() == "Automatic"
    view.ai_cores.setValue(2)
    view.ai_model.setChecked(False)
    assert not view.ai_cores.isEnabled()
    view.auto_correct.setChecked(False)
    assert not view.ai_model.isEnabled()
    assert view.save()
    saved = services.settings.load()
    assert (saved.auto_correct, saved.ai_model, saved.ai_cores) == (False, False, 2)


def test_pages_dialog_turns_moves_splits_and_saves(session, qtbot, tmp_path,
                                                   monkeypatch) -> None:
    from app.ui.pages_dialog import PagesDialog
    from app.ui.review_editor import ReviewEditor

    services, _jobs, users, context = session
    encoder = users["encoder"]
    record = services.documents.import_record(
        encoder, [_scan(tmp_path / "in", f"p{i}.png") for i in (1, 2, 3)],
        RecordMetadata(ref_no="PG-UI-1"))
    services.processing.process_record(record.id)
    one, two, three = services.documents.pages(record.id)
    ctx = context(encoder)
    dialog = PagesDialog(ctx, services.documents.get_record(record.id))
    qtbot.addWidget(dialog)
    dialog.load()
    assert dialog.list.count() == 3 and not dialog.save_button.isHidden()
    item = dialog.list.item(2)
    item.setSelected(True)
    dialog.move(-1)                                   # third page now second
    dialog.list.clearSelection()
    dialog.list.item(0).setSelected(True)
    dialog.turn(90)
    dialog.split()                                    # the first page cut in two
    assert dialog.list.count() == 4
    assert "left half" in dialog.list.item(0).text()
    dialog.list.clearSelection()
    dialog.list.item(3).setSelected(True)
    dialog.toggle_removed()
    assert "taken out" in dialog.list.item(3).text()
    dialog._save()
    edits = dialog.edits
    assert [e.uuid for e in edits] == [one.uuid, "", three.uuid, two.uuid]
    assert edits[0].part == "left" and edits[1].split_of == one.uuid
    assert edits[0].rotation == edits[1].rotation == 90 and edits[3].removed

    review = ReviewEditor(ctx)
    qtbot.addWidget(review)
    assert review.open_record(record.id) and review.pages_button.isEnabled()
    monkeypatch.setattr("app.ui.review_editor.confirm", lambda *_: True)
    review._apply_pages(edits)
    # the turned and split pages are queued and read; the moved one keeps its text
    qtbot.waitUntil(lambda: services.documents.get_record(record.id).status
                    == RecordStatus.NEEDS_REVIEW, timeout=20000)
    pages = services.documents.pages(record.id)
    assert [p.uuid for p in pages[::2]] == [one.uuid, three.uuid] and len(pages) == 3
    assert not any(p.needs_read for p in pages)


def test_review_offers_to_remove_or_read_blank_pages(session, qtbot, tmp_path) -> None:
    from app.ui.review_editor import ReviewEditor

    services, _jobs, users, context = session
    encoder = users["encoder"]
    page = _scan(tmp_path / "in", "p1.png")
    blank = tmp_path / "in" / "blank.png"
    Image.new("L", (1240, 1754), 250).save(blank, dpi=(300, 300))
    record = services.documents.import_record(encoder, [page, blank],
                                              RecordMetadata(ref_no="PG-UI-2"))
    services.processing.process_record(record.id)
    review = ReviewEditor(context(encoder))
    qtbot.addWidget(review)
    review.open_record(record.id)
    assert review.blank_bar.isVisibleTo(review) and "2" in review.blank_label.text()
    assert "(blank)" in review.page_box.itemText(1)
    review.remove_blank_pages()
    assert len(services.documents.pages(record.id)) == 1
    assert not review.blank_bar.isVisibleTo(review)


def test_redact_dialog_marks_finds_saves_and_exports(session, qtbot, tmp_path) -> None:
    from PySide6.QtCore import QRectF, Qt

    from app.services.settings_service import AppSettings
    from app.ui.redact_dialog import RedactDialog
    from app.ui.review_editor import ReviewEditor

    services, _jobs, users, context = session
    settings = services.settings.load()
    services.settings.save(users["admin"], AppSettings(**{**settings.__dict__,
                                                          "redact_terms": ["Katibayan"]}))
    rid = _read_record(services, tmp_path, users["encoder"])
    review = ReviewEditor(context(users["encoder"]))
    qtbot.addWidget(review)
    review.open_record(rid)
    assert review.redact_button.isEnabled()
    dialog = RedactDialog(context(users["encoder"]), services.documents.get_record(rid))
    qtbot.addWidget(dialog)
    assert not dialog.export_button.isEnabled()  # not approved yet
    dialog._toggle_word(0)                       # "Republic" clicked
    dialog._add_box(QRectF(10, 10, 120, 40))     # an area dragged over
    dialog.find()                                # "Katibayan" is on the list
    assert dialog.list.count() == 3 and "Name on the list" in dialog.list.item(2).text()
    dialog.list.item(1).setCheckState(Qt.CheckState.Unchecked)  # the box may stay
    assert dialog.save() and len(services.redactions.marks(rid)) == 2
    dialog._toggle_word(0)                       # clicked again: no longer marked
    assert dialog.save() and len(services.redactions.marks(rid)) == 1

    services.documents.submit_for_review(users["encoder"], rid)
    services.documents.approve(users["reviewer"], rid)
    dialog = RedactDialog(context(users["reviewer"]), services.documents.get_record(rid))
    qtbot.addWidget(dialog)
    assert dialog.export_button.isEnabled() and dialog.list.count() == 1
    dialog.export()
    assert dialog.result is not None
    assert {p.name for p in dialog.result.files.values()} == {
        "ORD-page-redacted.pdf", "ORD-page-redacted.docx"}


def test_redact_dialog_keeps_marks_per_page_and_draws_boxes(session, qtbot, tmp_path) -> None:
    from PySide6.QtCore import QPoint, Qt

    from app.ui.redact_dialog import RedactDialog

    services, _jobs, users, context = session
    record = services.documents.import_record(
        users["encoder"], [_scan(tmp_path / "in", "one.png"), _scan(tmp_path / "in", "two.png")],
        RecordMetadata(ref_no="ORD-two", title="Two pages"))
    services.processing.process_record(record.id)
    dialog = RedactDialog(context(users["encoder"]), services.documents.get_record(record.id))
    qtbot.addWidget(dialog)
    dialog.show()
    dialog._toggle_word(0)
    dialog.page_box.setCurrentIndex(1)          # the scene is rebuilt for page 2
    dialog._toggle_word(1)
    dialog.draw_button.setChecked(True)
    view = dialog.view.viewport()
    middle = view.rect().center()               # the fitted page is centred in the view
    qtbot.mousePress(view, Qt.MouseButton.LeftButton, pos=middle - QPoint(30, 20))
    qtbot.mouseMove(view, middle + QPoint(30, 20))
    qtbot.mouseRelease(view, Qt.MouseButton.LeftButton, pos=middle + QPoint(30, 20))
    assert dialog.list.count() == 3
    dialog.page_box.setCurrentIndex(0)          # and back: page 1's mark is drawn again
    assert len(dialog.view._boxes) == 1
    dialog.page_box.setCurrentIndex(1)
    assert len(dialog.view._boxes) == 2
    assert dialog.save()
    pages = {m.page_id for m in services.redactions.marks(record.id)}
    assert len(pages) == 2
    dialog.close()

    from PIL import Image, ImageDraw

    for page in services.documents.pages(record.id):  # both pages come out differently
        path = services.documents.abs_path(page.display_path)
        with Image.open(path) as image:
            changed = image.copy()
        ImageDraw.Draw(changed).rectangle((0, 0, 60, 60), fill=0)
        changed.save(path)
    again = RedactDialog(context(users["encoder"]), services.documents.get_record(record.id))
    qtbot.addWidget(again)
    again.show()
    assert not again.stale_bar.isHidden() and "1, 2" in again.stale_label.text()
    assert all("check again" in item.text() for item in again._items())
    assert not again.checked_button.isEnabled()  # page 2 not looked at yet
    again.page_box.setCurrentIndex(1)
    assert again.checked_button.isEnabled()
    again.checked_button.click()
    assert again.stale_bar.isHidden() and services.redactions.stale_pages(record.id) == []
    assert not any("check again" in item.text() for item in again._items())


def test_settings_lists_blank_pages_and_scanner_folder(session, qtbot, tmp_path,
                                                        monkeypatch) -> None:
    from app.services.audit import list_audit

    errors: list[str] = []
    monkeypatch.setattr("app.ui.settings_view.show_error",
                        lambda _parent, exc, *_args: errors.append(exc.code))
    services, _jobs, users, context = session
    ctx = context(users["admin"])
    view = SettingsView(ctx)
    qtbot.addWidget(view)
    assert view.toggles["skip_blank"].isChecked()
    view.toggles["skip_blank"].setChecked(False)
    view.office_words.setPlainText("Brgy. Tacloban\n  San  Jose \nsan jose\n\nCatbalogan")
    assert view.office_count.text() == "3 entries"
    view.redact_terms.setPlainText("Juana Santos")
    view.watch_folder.setText(str(tmp_path / "missing"))
    assert not view.save() and errors == ["watch_folder_missing"]
    scanner = tmp_path / "scanner"
    scanner.mkdir()
    view.watch_folder.setText(str(scanner))
    with qtbot.waitSignal(view.watch_folder_changed, timeout=1000):
        assert view.save()
    saved = services.settings.load()
    assert saved.skip_blank is False
    assert saved.office_words == ["Brgy. Tacloban", "San Jose", "Catbalogan"]
    assert saved.redact_terms == ["Juana Santos"]
    assert ctx.config.watch_folder == str(scanner.resolve())
    assert view.office_words.toPlainText() == "Brgy. Tacloban\nSan Jose\nCatbalogan"
    entry = next(e for e in list_audit(services.db) if e.action == "settings_change")
    assert "Juana" not in str(entry.details) and "Tacloban" not in str(entry.details)
    view.watch_folder.setText(str(services.archive_root))
    assert not view.save() and errors[-1] == "watch_folder_in_archive"


def test_main_window_watches_the_scanner_folder(session, qtbot, tmp_path) -> None:
    from app.ui.main_window import MainWindow

    _services, _jobs, users, context = session
    scanner = tmp_path / "scanner"
    scanner.mkdir()
    ctx = context(users["encoder"])
    ctx.config.watch_folder = str(scanner)
    window = MainWindow(ctx)
    qtbot.addWidget(window)
    assert window.scanner.folder == scanner.resolve()
    assert window.import_view.watch_label.isVisibleTo(window.import_view)
    assert str(scanner.resolve()) in window.import_view.watch_label.text()
    window.scanner.stop()
    scanner.rmdir()  # gone (a network drive not connected): not watched, and said so
    gone = MainWindow(context(users["reviewer"]))
    qtbot.addWidget(gone)
    assert gone.scanner.folder is None
    assert not gone.import_view.watch_label.isVisibleTo(gone.import_view)
    assert "not found" in gone.statusBar().currentMessage()


# --------------------------------------------------------------------------- application
def test_second_copy_cannot_open_the_same_archive(fake_services, qtbot, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication

    from app.main import AppController
    from tests.fakes import FakeEngine

    make_users(fake_services)
    config = BootstrapConfig(archive_root=str(fake_services.archive_root))
    first = AppController(QApplication.instance(), config, FakeEngine)
    monkeypatch.setattr(LoginDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    assert not first.start()  # sign-in cancelled, but the archive is open and locked
    assert first.lock is not None
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    second = AppController(QApplication.instance(), config, FakeEngine)
    assert second._open_archive() is None
    first.shutdown()
    assert second._lock_archive(fake_services.archive_root)
    second.shutdown()


def test_controller_signs_in_and_shows_window(fake_services, qtbot, monkeypatch) -> None:
    from PySide6.QtWidgets import QApplication

    from app.main import AppController
    from tests.fakes import FakeEngine

    make_users(fake_services)

    def sign_in(self):
        self.user = fake_services.auth.authenticate("reviewer1", "Reviewer#2024")
        return QDialog.DialogCode.Accepted

    def forced_change(self):  # accounts made by an administrator must pick a new password
        self.current.setText("Reviewer#2024")
        self.new.setText("Reviewer#2025")
        self.confirm.setText("Reviewer#2025")
        self.save()
        return self.result()

    monkeypatch.setattr(LoginDialog, "exec", sign_in)
    monkeypatch.setattr(ChangePasswordDialog, "exec", forced_change)
    config = BootstrapConfig(archive_root=str(fake_services.archive_root))
    controller = AppController(QApplication.instance(), config, FakeEngine)
    monkeypatch.setattr(controller.app, "quit", lambda: None)
    assert controller.start()
    window = controller.window
    assert window is not None and window.ctx.user.username == "reviewer1"
    assert not window.ctx.user.must_change_password
    assert "admin" not in window.screens
    window.close()
    controller.shutdown()


@pytest.mark.slow
def test_self_test_command_reports_working_install(engine, tmp_path) -> None:
    env = dict(os.environ, ARCHIVESCAN_HOME=str(tmp_path / "home"), QT_QPA_PLATFORM="offscreen")
    result = subprocess.run([sys.executable, "-m", "app.main", "--self-test"], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    assert '"ocr_ready": true' in result.stdout
    assert '"ocr_probe": "ARCHIVE SCAN 2024"' in result.stdout
    assert '"pdf": true' in result.stdout and '"word_bridge": true' in result.stdout
    ai = json.loads(result.stdout)["ai"]
    assert ai["word_lists"] > 100000  # read from the bundled Tesseract language files
    assert ai["installed"] == (find_ai_pack() is not None) and "probe" not in ai


# --------------------------------------------------------------------------- licence
def test_licence_screen_status_bar_and_read_only_import(session, qtbot, tmp_path,
                                                        monkeypatch) -> None:
    from app.licensing import ed25519
    from app.licensing.licence import make_licence_text
    from app.services.licence_service import TRIAL_DAYS, LicenceService
    from app.ui.licence_dialog import LicenceDialog

    services, _jobs, users, context = session
    seed = bytes(range(32))
    day = {"now": dt.datetime(2027, 1, 4, 12, tzinfo=dt.UTC)}
    licence = LicenceService(services.db, clock=lambda: day["now"],
                             machine=lambda: "71P0-1PKQ-QMGM-W9VT",
                             trusted={1: ed25519.public_key(seed)},
                             state_file=tmp_path / "licence-state.json")
    services.licence = licence
    services.documents.licence = licence

    window = MainWindow(context(users["admin"]))
    qtbot.addWidget(window)
    assert window.licence_button.text() == "Trial: 30 day(s) left"
    assert window.licence_banner.isHidden() and window.import_view.licence_note.isHidden()

    day["now"] += dt.timedelta(days=TRIAL_DAYS)
    status = window.refresh_licence(fresh=True)
    assert not status.allows_new_work
    assert window.licence_button.objectName() == "licenceWarning"
    view = window.import_view
    assert not view.licence_note.isHidden() and "Help > Licence" in view.licence_note.text()
    view.add_paths([_scan(tmp_path / "in", "late.png")])
    assert not view.import_button.isEnabled()
    late = MainWindow(context(users["encoder"]))       # signs in after the trial
    qtbot.addWidget(late)
    assert not late.licence_banner.isHidden() and "Help > Licence" in late.licence_text.text()

    dialog = LicenceDialog(context(users["admin"]))
    qtbot.addWidget(dialog)
    assert dialog.code.text() == "71P0-1PKQ-QMGM-W9VT" and not dialog.install_button.isHidden()
    dialog.installed.connect(window._on_licence_installed)
    file = tmp_path / "office.lic"
    file.write_text(make_licence_text({
        "licence_id": "4f1c2a5e-0000-4000-8000-000000000001", "customer": "Sample Office",
        "plan": "Office", "pcs": 1, "machines": ["71P0-1PKQ-QMGM-W9VT"],
        "starts": "2027-01-01", "ends": "2027-12-31", "issued": "2026-12-20T00:00:00+00:00"},
        seed, 1), encoding="utf-8")
    monkeypatch.setattr(QMessageBox, "information", lambda *_args: None)
    assert dialog.install(file)
    assert dialog.customer.text() == "Sample Office"
    assert window.licence_button.text() == "Licensed until 2027-12-31"
    assert view.licence_note.isHidden() and view.import_button.isEnabled()
    encoder_view = LicenceDialog(context(users["encoder"]))
    qtbot.addWidget(encoder_view)
    assert encoder_view.install_button.isHidden()
