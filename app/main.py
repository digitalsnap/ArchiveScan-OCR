"""Start ArchiveScan OCR: ``python -m app.main`` (or ``archivescan`` / ArchiveScanOCR.exe).

Opens the archive, signs a user in and shows the main window. ``--self-test`` checks that
the program's parts (Qt, database, Tesseract and its languages) work and exits.
"""

from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
import tempfile
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QTimer, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from app import APP_NAME, __version__, config, sysinfo
from app.config import BootstrapConfig
from app.data.db import MigrationError
from app.data.models import User
from app.engine.ocr.base import OcrEngine
from app.logsafe import SafeFormatter
from app.services.container import Services, default_engine, open_archive
from app.services.job_manager import JobManager
from app.ui.common import UiContext
from app.ui.dialogs import ChangePasswordDialog, FirstRunDialog, LoginDialog
from app.ui.licence_dialog import first_run_note
from app.ui.main_window import MainWindow
from app.ui.messages import message_for
from app.ui.theme import UI_IMAGES, apply_theme

log = logging.getLogger("archivescan")
LOG_FILE = "archivescan.log"
LOCK_FILE = ".archivescan.lock"


def setup_logging(level: int = logging.INFO) -> Path:
    """Rotating log file (1 MB x 5) in the user's ArchiveScan folder; never logs record text,
    nor the text of an error (see ``app.logsafe``)."""
    folder = config.log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / LOG_FILE
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, RotatingFileHandler):
            root.removeHandler(handler)
            handler.close()
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(SafeFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)

    def log_uncaught(kind, value, tb) -> None:
        logging.getLogger("archivescan").critical("Uncaught exception",
                                                  exc_info=(kind, value, tb))
        sys.__excepthook__(kind, value, tb)

    sys.excepthook = log_uncaught
    return path


def install_translator(app: QApplication, language: str) -> QTranslator | None:
    """Load resources/i18n/archivescan_<language>.qm (English needs none)."""
    if language == "en":
        return None
    translator = QTranslator(app)
    qm = config.resources_dir() / "i18n" / f"archivescan_{language}.qm"
    if translator.load(str(qm)):
        app.installTranslator(translator)
        return translator
    log.warning("Translation %s not found; using English", qm.name)
    return None


PROBE_TEXT = "ARCHIVE SCAN 2024"


def ocr_probe(engine: OcrEngine) -> str:
    """Read a small generated image through the whole pipeline; returns the text found."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    from app.engine.imageio import PageImage
    from app.engine.pipeline import PipelineOptions, process_page
    from app.engine.preprocess import PreprocessOptions

    image = Image.new("L", (1400, 360), 255)
    ImageDraw.Draw(image).text((80, 120), PROBE_TEXT, fill=0,
                               font=ImageFont.load_default(size=72))
    options = PipelineOptions(languages="eng", preprocess=PreprocessOptions(auto_rotate=False),
                              detect_tables=False)
    result = process_page(PageImage(np.array(image), 300, 0), engine, options)
    return " ".join(word.text for word in result.ocr.words)


def run_self_test(engine_factory: Callable[[], OcrEngine] = default_engine,
                  ai_probe: bool = False) -> dict[str, object]:
    """Check the bundled parts without touching the real archive. ``ok`` does not depend on
    the optional AI correction pack; ``ai_probe`` also starts the language model once."""
    report: dict[str, object] = {"app": f"{APP_NAME} {__version__}", "ok": True}
    report["qt_platform"] = QApplication.platformName()
    report["template"] = (config.resources_dir() / "lgu_template.docx").is_file()
    icons = config.resources_dir() / "icons"
    report["ui_images"] = all((icons / f"{name}.png").is_file() for name in UI_IMAGES)
    with tempfile.TemporaryDirectory(prefix="archivescan-selftest-") as tmp:
        try:
            services = open_archive(Path(tmp), engine_factory)
            report["schema_version"] = services.db.schema_version()
            ready, description = services.engine_status()
            report["ocr_engine"] = description
            report["ocr_ready"] = ready
            report["languages"] = services.processing.engine.available_languages() if ready else []
            if ready:
                text = ocr_probe(services.processing.engine)
                report["ocr_probe"] = text
                report["ocr_ready"] = PROBE_TEXT.split()[0] in text.upper()
            report["ai"] = ai_self_test(services, ai_probe)
        except Exception as exc:  # report, do not crash
            report["error"] = f"{type(exc).__name__}: {exc}"
            report["ocr_ready"] = False
    report["pdf"] = pdf_probe()
    from app.engine.exporters import doc_converter

    report["word_bridge"] = doc_converter.word_bridge_available()
    report["word"] = doc_converter.word_available()
    report["libreoffice"] = doc_converter.libreoffice_available()
    report["ok"] = bool(report["template"]) and bool(report["ui_images"]) \
        and bool(report["pdf"]) and bool(report["word_bridge"]) \
        and bool(report.get("ocr_ready")) and "error" not in report
    return report


def ai_self_test(services: Services, probe: bool) -> dict[str, object]:
    """The optional AI correction pack: installed, usable here, word lists, and (``probe``)
    whether the language model really starts and answers through the helper process."""
    from app.engine.correct.base import ChooserStopped
    from app.services.correction import ModelGate, speed_test

    status = ModelGate(services.settings).status()
    report: dict[str, object] = {"installed": status.installed, "usable": status.usable,
                                 "reason": status.reason, "model": status.name}
    try:
        report["word_lists"] = len(services.correction.lexicon())
    except Exception as exc:  # report, do not crash
        report["word_lists_error"] = f"{type(exc).__name__}: {exc}"
    pack = config.find_ai_pack()
    if probe and pack is not None:
        try:
            result = speed_test(pack, sysinfo.model_threads(0))
            report["probe"] = {"ok": result.answers_ok,
                               "load_seconds": round(result.load_seconds, 1),
                               "seconds_per_word": round(result.seconds_per_word, 2)}
        except ChooserStopped as exc:
            report["probe"] = {"ok": False, "error": exc.code}
    return report


def pdf_probe() -> bool:
    """Make a one-page PDF and read it back the way an import does (pypdfium2 and ctypes)."""
    try:
        import pypdfium2 as pdfium

        from app.engine.imageio import load_pages

        with tempfile.TemporaryDirectory(prefix="archivescan-pdf-") as tmp:
            path = Path(tmp) / "probe.pdf"
            pdf = pdfium.PdfDocument.new()
            pdf.new_page(200, 100)
            pdf.save(str(path))
            pdf.close()
            return len(load_pages(path)) == 1
    except Exception:  # missing DLL, broken bundle: the report says False
        log.exception("PDF self-test failed")
        return False


class AppController(QObject):
    """Owns the archive, the OCR queue and the sign-in / main-window cycle."""

    def __init__(self, app: QApplication, cfg: BootstrapConfig,
                 engine_factory: Callable[[], OcrEngine] = default_engine) -> None:
        super().__init__()
        self.app = app
        self.config = cfg
        self.engine_factory = engine_factory
        self.services: Services | None = None
        self.jobs: JobManager | None = None
        self.window: MainWindow | None = None
        self.lock: QLockFile | None = None

    # ----------------------------------------------------------------- start-up
    def start(self) -> bool:
        """Open the archive and sign in. False if the user gave up."""
        services = self._open_archive()
        if services is None:
            return False
        self.services = services
        settings = services.settings.load()
        self.jobs = JobManager(services.processing, settings.effective_workers,
                               correction=services.correction, parent=self)
        recovered = self.jobs.resume_interrupted()
        if recovered:
            log.info("Resumed %d record(s) interrupted at the last shutdown", len(recovered))
        if not services.auth.has_users():
            status = services.licence.status()
            first = FirstRunDialog(services.auth, str(services.archive_root),
                                   first_run_note(status), not status.allows_new_work)
            if first.exec() != QDialog.DialogCode.Accepted or first.user is None:
                return False
            user: User | None = first.user
        else:
            user = self.sign_in()
        if user is None:
            return False
        self.show_window(user)
        return True

    def _open_archive(self) -> Services | None:
        while True:
            root = self.config.archive_path
            try:
                root.mkdir(parents=True, exist_ok=True)
                if not self._lock_archive(root):
                    return None
                return open_archive(root, self.engine_factory)
            except (OSError, sqlite3.Error, MigrationError):
                log.exception("Could not open the archive")
                self._unlock()
                choice = self._ask_archive_problem(root)
                if choice == "quit":
                    return None
                if choice == "choose":
                    folder = QFileDialog.getExistingDirectory(None, APP_NAME, str(root.parent))
                    if folder:
                        self.config.archive_root = folder
                        try:
                            self.config.save()
                        except OSError:
                            log.exception("Could not save config.json")

    def _ask_archive_problem(self, root: Path) -> str:
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME,
                          message_for("archive_unavailable", path=str(root)))
        choose = box.addButton(self.tr("Choose another folder…"),
                               QMessageBox.ButtonRole.ActionRole)
        retry = box.addButton(self.tr("Try again"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Quit"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        return "choose" if clicked is choose else "retry" if clicked is retry else "quit"

    def _lock_archive(self, root: Path) -> bool:
        """Only one running copy per archive folder (protects the OCR queue)."""
        lock = QLockFile(str(root / LOCK_FILE))
        lock.setStaleLockTime(0)  # same-PC locks of dead processes are still detected
        if lock.tryLock(200):
            self.lock = lock
            return True
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, self.tr(
            "ArchiveScan OCR is already open with this archive folder, on this computer or on "
            "another one. Close the other copy first.\n\nIf you are sure no other copy is "
            "running (for example after a power cut on another computer), you can open the "
            "archive anyway."))
        force = box.addButton(self.tr("Open anyway"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(self.tr("Quit"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is force:
            lock.removeStaleLockFile()
            if lock.tryLock(200):
                self.lock = lock
                log.warning("Archive lock taken over at the user's request")
                return True
        return False

    def _unlock(self) -> None:
        if self.lock is not None:
            self.lock.unlock()
            self.lock = None

    # ----------------------------------------------------------------- session
    def sign_in(self) -> User | None:
        """Sign-in dialog, plus the forced password change after a reset."""
        assert self.services is not None
        auth = self.services.auth
        while True:
            dialog = LoginDialog(auth)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.user is None:
                return None
            user = dialog.user
            if user.must_change_password:
                change = ChangePasswordDialog(auth, user, forced=True)
                if change.exec() != QDialog.DialogCode.Accepted:
                    continue
                user = change.user
            return user

    def show_window(self, user: User) -> MainWindow:
        """Open the main window for a signed-in user."""
        assert self.services is not None and self.jobs is not None
        ctx = UiContext(services=self.services, user=user, jobs=self.jobs, config=self.config)
        window = MainWindow(ctx)
        window.signed_out.connect(self._on_signed_out)
        window.closed.connect(self.quit)
        window.show()
        self.window = window
        return window

    def _on_signed_out(self) -> None:
        self.window = None
        QTimer.singleShot(0, self._sign_in_again)

    def _sign_in_again(self) -> None:
        user = self.sign_in()
        if user is None:
            self.quit()
        else:
            self.show_window(user)

    def quit(self) -> None:
        """Stop the OCR queue and leave the event loop."""
        self.shutdown()
        self.app.quit()

    def shutdown(self) -> None:
        """Let workers stop between pages; unfinished records resume next time."""
        if self.jobs is not None:
            self.jobs.shutdown()
        self._unlock()


def main(argv: list[str] | None = None) -> int:
    """Program entry point."""
    parser = argparse.ArgumentParser(prog="archivescan", description=APP_NAME)
    parser.add_argument("--self-test", action="store_true",
                        help="check the installation and exit (0 = everything works)")
    parser.add_argument("--ai-probe", action="store_true",
                        help="with --self-test: also start the language model once")
    parser.add_argument("--archive", help="use this archive folder instead of the saved one")
    parser.add_argument("--word-to-doc", nargs=2, metavar=("DOCX", "DOC"),
                        help=argparse.SUPPRESS)  # helper process for the .doc export
    parser.add_argument("--ai-worker", nargs=3, metavar=("RUNTIME", "MODEL", "THREADS"),
                        help=argparse.SUPPRESS)  # helper process for the language model
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.word_to_doc:  # no window and no log: the export that started it reports problems
        from app.engine.exporters.doc_converter import word_helper

        return word_helper(Path(args.word_to_doc[0]), Path(args.word_to_doc[1]))
    if args.ai_worker:  # no window and no log: answers questions on its pipes only
        from app.engine.correct.llama_corrector import serve

        runtime, model, threads = args.ai_worker
        return serve(Path(runtime), Path(model), int(threads) if threads.isdigit() else 1)

    log_path = setup_logging()
    log.info("%s %s starting", APP_NAME, __version__)
    QApplication.setApplicationName(APP_NAME)
    QApplication.setOrganizationName("ArchiveScan")
    QApplication.setApplicationVersion(__version__)
    app = QApplication.instance() or QApplication([sys.argv[0] if sys.argv else APP_NAME])

    if args.self_test:
        report = run_self_test(ai_probe=args.ai_probe)
        text = json.dumps(report, indent=2, ensure_ascii=False)
        (log_path.parent / "self-test.json").write_text(text, encoding="utf-8")
        if sys.stdout is not None:
            print(text)
        return 0 if report["ok"] else 1

    apply_theme(app)
    icon = config.resources_dir() / "icons" / "archivescan.png"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    cfg = BootstrapConfig.load()
    if args.archive:
        cfg.archive_root = args.archive
    install_translator(app, cfg.ui_language)
    app.setQuitOnLastWindowClosed(False)

    controller = AppController(app, cfg)
    app.aboutToQuit.connect(controller.shutdown)
    if not controller.start():
        controller.shutdown()
        return 0
    code = app.exec()
    log.info("%s closed", APP_NAME)
    return code


if __name__ == "__main__":
    sys.exit(main())
