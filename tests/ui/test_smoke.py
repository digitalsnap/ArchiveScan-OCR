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
from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton

from app.config import AiPack, BootstrapConfig, find_ai_pack
from app.data.models import AiState, RecordStatus, Role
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
    window = MainWindow(context(users["encoder"]))
    qtbot.addWidget(window)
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
    assert view.table.rowCount() == 2
    assert not view.dpi_warning.isHidden()
    view.each_record.setChecked(True)
    view.form.ref_no.setText("RES-2024-07")
    with qtbot.waitSignal(view.imported, timeout=5000) as signal:
        view.do_import()
    ids = signal.args[0]
    assert len(ids) == 2 and view.table.rowCount() == 0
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
    reviewer_view.export()
    record = services.documents.get_record(record_id)
    assert record.status == RecordStatus.ARCHIVED
    docx = services.exports.output_dir(record) / "ORD-page.docx"
    text = "\n".join(p.text for p in Document(str(docx)).paragraphs)
    assert "KATIBAYAN" in text
    assert (docx.parent / "manifest.json").is_file()

    def fake_doc(_docx: Path, out: Path) -> Path:
        out.write_bytes(b"doc")
        return out

    # .doc goes through the wait window; Word itself is tested in tests/unit/test_exporters.py
    monkeypatch.setattr(doc_converter, "available", lambda: True)
    monkeypatch.setattr(doc_converter, "convert_docx_to_doc", fake_doc)
    monkeypatch.setattr(ExportDialog, "formats", lambda self: ("docx", "doc"))
    reviewer_view.export()
    assert (docx.parent / "ORD-page.doc").read_bytes() == b"doc"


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
