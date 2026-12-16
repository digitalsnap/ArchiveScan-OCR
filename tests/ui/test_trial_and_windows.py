"""What staff see when the trial ends, and windows that fit a small or enlarged screen."""

from __future__ import annotations

import datetime as dt
import sqlite3

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton, QWidget

from app.config import BootstrapConfig
from app.data.models import RecordStatus
from app.licensing import ed25519
from app.services.document_service import RecordMetadata
from app.services.job_manager import JobManager
from app.services.licence_service import TRIAL_DAYS, LicenceService
from app.ui import common, main_window, queue_view
from app.ui.common import CutTitle, UiContext, fit_to_screen
from app.ui.dialogs import ExportDialog
from app.ui.licence_dialog import LicenceDialog
from app.ui.main_window import MainWindow
from app.ui.pages_dialog import PagesDialog
from app.ui.redact_dialog import RedactDialog
from app.ui.theme import apply_theme
from app.ui.wrap_row import WrapRow
from tests.conftest import make_users
from tests.ui.test_smoke import _scan

pytestmark = pytest.mark.ui
SMALL = QSize(1093, 574)  # 1366 x 768 with Windows at 125 %, less the taskbar


@pytest.fixture
def themed(qapp):
    """The program's own look (sizes depend on it), put back afterwards."""
    style, palette, font = qapp.style().objectName(), qapp.palette(), qapp.font()
    qapp.setFont(QFont("Segoe UI", 9))
    apply_theme(qapp)
    yield
    qapp.setStyleSheet("")
    qapp.setStyle(style)
    qapp.setPalette(palette)
    qapp.setFont(font)


@pytest.fixture
def office(fake_services, qtbot, tmp_path, monkeypatch):
    """(main window of an administrator, the day to change, record ids)."""
    monkeypatch.setattr(BootstrapConfig, "save", lambda _self: None)
    admin, encoder, _reviewer = make_users(fake_services)
    day = {"now": dt.datetime(2027, 1, 4, 12, tzinfo=dt.UTC)}
    licence = LicenceService(fake_services.db, clock=lambda: day["now"],
                             machine=lambda: "71P0-1PKQ-QMGM-W9VT",
                             trusted={7: ed25519.public_key(bytes(range(32)))},
                             state_file=tmp_path / "licence-state.json")
    fake_services.licence = licence
    fake_services.documents.licence = licence
    files = [_scan(tmp_path / "in", n) for n in ("a.png", "b.png")]
    record = fake_services.documents.import_record(encoder, files, RecordMetadata(title="Plan"))
    fake_services.processing.process_record(record.id)
    waiting = [fake_services.documents.import_record(
        encoder, [_scan(tmp_path / "in", f"w{n}.png")], RecordMetadata()).id for n in range(2)]
    jobs = JobManager(fake_services.processing, workers=1)
    ctx = UiContext(services=fake_services, user=admin, jobs=jobs,
                    config=BootstrapConfig(archive_root=str(fake_services.archive_root)))
    window = MainWindow(ctx)
    window.show()
    yield window, day, [record.id, *waiting]
    window._signing_out = True
    with qtbot.waitSignal(window.destroyed, timeout=5000):
        window.close()
    jobs.shutdown()


# --------------------------------------------------------------------------- the trial
def test_every_place_agrees_about_the_trial_the_next_day(office) -> None:
    window, day, _ids = office
    assert window.licence_banner.isHidden()
    day["now"] += dt.timedelta(days=TRIAL_DAYS - 3)
    window._licence_day -= dt.timedelta(days=1)  # as after midnight
    window._licence_tick()
    assert not window.licence_banner.isHidden() and "3 day(s) left" in window.licence_text.text()
    assert window.days_tile.days == 3 and window.days_tile.warning
    window.licence_banner.hide()
    window.refresh_licence(fresh=True)
    assert window.licence_banner.isHidden()  # put away, and nothing new to say
    day["now"] += dt.timedelta(days=3)
    window.refresh_licence(fresh=True)
    assert not window.licence_banner.isHidden() and "has ended" in window.licence_text.text()
    assert window.days_tile.days == 0 and not window.import_view.licence_note.isHidden()


def test_one_message_when_nothing_can_be_read(office, monkeypatch) -> None:
    window, day, ids = office
    docs = window.ctx.services.documents
    with window.ctx.services.db.transaction() as conn:
        conn.execute("UPDATE records SET status = 'failed' WHERE id IN (?, ?)", ids[1:])
    told: list[str] = []
    monkeypatch.setattr(queue_view, "show_error", lambda _parent, exc: told.append(exc.code))
    day["now"] += dt.timedelta(days=TRIAL_DAYS)
    window.ctx.services.licence.status(fresh=True)
    queue = window.queue
    queue.refresh()
    queue.slides.selectAll()
    queue.retry_selected()
    queue.process_waiting()
    assert told == ["trial_ended", "trial_ended"]  # one for each button pressed
    assert docs.get_record(ids[1]).status == RecordStatus.FAILED
    assert window.days_tile.days == 0  # the refusal is shown everywhere at once


def test_page_tools_say_first_what_the_ended_trial_stops(office, qtbot) -> None:
    window, day, ids = office
    day["now"] += dt.timedelta(days=TRIAL_DAYS)
    window.ctx.services.licence.status(fresh=True)
    dialog = PagesDialog(window.ctx, window.ctx.services.documents.get_record(ids[0]), window)
    dialog.load()
    dialog.list.setCurrentRow(0)
    assert not dialog.left_button.isEnabled() and not dialog.split_button.isEnabled()
    assert dialog.later_button.isEnabled() and dialog.remove_button.isEnabled()
    dialog.toggle_removed()
    assert dialog.remove_button.isEnabled()  # taken out just now: it can go back unread
    dialog.reject()


# --------------------------------------------------------------------------- the lock
def test_the_screen_is_hidden_even_when_the_disk_fails(office, monkeypatch, qtbot) -> None:
    window, _day, ids = office
    window.open_record(ids[0])
    QTest.keyClicks(window.review.editor, "Typed ")

    def broken(*_args, **_kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(window.ctx.services.documents, "save_draft", broken)
    monkeypatch.setattr(window.ctx.services.auth, "record_logout", broken)
    window.lock_session()
    assert window.centralWidget().isHidden() and window._lock_dialog is not None
    # signing out would lose the text: it is asked, and No goes back to the lock
    monkeypatch.setattr(main_window, "confirm", lambda *_a: False)
    window._lock_dialog.done(2)
    assert window._locked and window._lock_dialog is not None
    assert window.centralWidget().isHidden()
    told: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda _p, _t, text, *_a: told.append(text)))
    window._lock_dialog.user = window.ctx.user
    window._lock_dialog.accept()
    assert len(told) == 1 and "save them now" in told[0]
    assert "Typed" in window.review.editor.toPlainText() and not window._locked
    window.review.editor.set_clean()


# --------------------------------------------------------------------------- windows
def test_windows_fit_an_enlarged_screen(themed, office, monkeypatch) -> None:
    window, _day, ids = office
    least = window.minimumSizeHint()
    assert least.width() <= SMALL.width() and least.height() <= SMALL.height()

    class Screen:
        """A small screen."""

        def availableGeometry(self) -> QRect:
            """All of it but the taskbar."""
            return QRect(0, 0, SMALL.width() + 16, SMALL.height() + 40)

    monkeypatch.setattr(QWidget, "screen", lambda _self: Screen())
    record = window.ctx.services.documents.get_record(ids[0])
    for dialog in (PagesDialog(window.ctx, record, window),
                   RedactDialog(window.ctx, record, window),
                   ExportDialog({"doc": True, "pdfa": True}, False, window),
                   LicenceDialog(window.ctx, window)):
        fit_to_screen(dialog)
        size = dialog.size()
        assert size.width() <= SMALL.width() and size.height() <= SMALL.height(), type(dialog)
        layout = QWidget.layout(dialog)
        needed = layout.totalMinimumHeightForWidth(size.width()) \
            if isinstance(dialog, (PagesDialog, RedactDialog)) \
            else layout.totalHeightForWidth(size.width())  # words only: all of them show
        assert size.height() >= needed, type(dialog)
        dialog.deleteLater()


def test_adding_files_does_not_make_the_window_grow(themed, office, tmp_path) -> None:
    window, _day, _ids = office
    window.resize(SMALL)
    window.go("import")
    QApplication.processEvents()
    size = window.size()
    window.import_view.add_paths([_scan(tmp_path / "in", "new.png")])
    QApplication.processEvents()
    assert window.size() == size
    form = window.import_view.form
    assert form.width() >= form.minimumSizeHint().width()  # no field cut at the right


def test_the_list_keeps_its_titles_in_a_narrow_window(themed, office) -> None:
    window, _day, _ids = office
    queue = window.queue
    window.go("queue")
    queue.show_as("list")
    names = queue.model.COLUMNS
    for width, kind_hidden in ((SMALL.width(), True), (1600, False)):
        window.resize(width, SMALL.height())
        QApplication.processEvents()
        assert queue.table.isColumnHidden(names.index("type")) is kind_hidden
        assert queue.table.columnWidth(names.index("title")) >= queue_view.TITLE_LEAST - 10
        assert not queue.table.horizontalScrollBar().maximum(), width


def test_show_dialog_fits_the_window_first(office, monkeypatch) -> None:
    fitted: list[QWidget] = []
    monkeypatch.setattr(common, "fit_to_screen", fitted.append)
    monkeypatch.setattr(QDialog, "exec", lambda _self: 0)
    dialog = QDialog()
    common.show_dialog(dialog)
    assert fitted == [dialog]


def test_buttons_go_on_in_another_line(qtbot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    row = WrapRow()
    host.setLayout(row)
    buttons = [QPushButton(f"A longer button {n}") for n in range(4)]
    for n, button in enumerate(buttons):
        if n == 3:
            row.add_gap()
        row.addWidget(button)
    host.resize(row.sizeHint().width() + 100, 60)
    host.show()
    assert len({b.y() for b in buttons}) == 1
    assert buttons[3].geometry().right() == host.rect().right()  # at the right edge
    host.resize(buttons[0].width() * 2 + 20, 200)
    qtbot.waitUntil(lambda: buttons[2].y() > buttons[0].y(), timeout=2000)
    assert buttons[3].y() == buttons[2].y() and buttons[1].y() == buttons[0].y()
    assert row.heightForWidth(host.width()) == 2 * buttons[0].height() + row.spacing()
    buttons[1].hide()
    assert row.minimumSize().width() < host.width()


def test_a_long_title_ends_in_dots(qtbot) -> None:
    title = CutTitle()
    qtbot.addWidget(title)
    title.resize(160, 30)
    title.show()
    title.show_text("BRGY-2024-0102 — Mga pahayag at kautusan, 1996")
    assert title.text().endswith("…") and title.toolTip() == title.whole
    title.resize(900, 30)
    assert title.text() == title.whole and not title.toolTip()


# --------------------------------------------------------------------------- keyboard
def test_the_keyboard_can_be_seen_in_slides_and_list(office, qtbot) -> None:
    window, _day, _ids = office
    queue = window.queue
    window.activateWindow()
    for view, widget in (("slides", queue.slides), ("list", queue.table)):
        queue.show_as(view)
        widget.setCurrentIndex(queue.model.index(0, 0))
        window.nav.setFocus()
        qtbot.wait(30)
        away = widget.viewport().grab().toImage()
        widget.setFocus(Qt.FocusReason.TabFocusReason)
        qtbot.wait(30)
        assert widget.hasFocus() and widget.viewport().grab().toImage() != away, view


def test_screen_readers_hear_title_and_status(office) -> None:
    window, _day, ids = office
    model = window.queue.model
    row = next(n for n, r in enumerate(model.records) if r.id == ids[0])
    text = model.index(row, 0).data(Qt.ItemDataRole.AccessibleTextRole)
    assert "Plan" in text and "Needs review" in text
    for widget in (window.nav, window.queue.slides, window.queue.table, window.search.list,
                   window.search.query, window.admin.audit.table, window.settings.office_words,
                   window.review.strip):
        assert widget.accessibleName(), widget
