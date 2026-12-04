"""Save a screenshot of every screen and dialog, for design reviews.

Builds a throw-away archive in a temp folder with the synthetic samples (real Tesseract
reading, made-up records and users only), then grabs each screen offscreen at a typical
office-PC size. Nothing in the user's own archive is touched.

Run:  python tools/screenshots.py [--out DIR] [--size 1366x768] [--lang en|fil]
Default output: tests/_output/screens/
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "tests" / "fixtures" / "samples"
RECORDS = (  # sample, reference number, title, office, document type, what happens to it
    ("logo_fil_01.png", "BRGY-2023-0114", "Katibayan ng Paninirahan - L. Pascual",
     "Barangay Poblacion", "Certification", "review"),
    ("table_eng_01.png", "TRS-2021-0032", "Summary of Collections, March 2021",
     "Municipal Treasurer", "Report", "approved"),
    ("banner_eng_01.png", "MO-2011-075", "Memorandum Order No. 75, s. 2011",
     "Office of the Mayor", "Memorandum", "returned"),
    ("clean_eng_01.png", "LCR-2020-0472", "Birth certification - R. Garcia",
     "Civil Registrar", "Certification", "review"),
    ("twocolumn_eng_01.png", "SB-RES-2010-101", "Resolution No. 101-2010",
     "Sangguniang Bayan", "Resolution", "waiting"),
)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "tests" / "_output" / "screens")
    parser.add_argument("--size", default="1366x768", help="main window size, e.g. 1920x1080")
    parser.add_argument("--lang", default="en", choices=("en", "fil"))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Write one PNG per screen into ``--out``."""
    args = _parse(argv)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
    sys.path.insert(0, str(ROOT))

    from PySide6.QtCore import QCoreApplication, QTimer
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QWidget

    from app.config import BootstrapConfig
    from app.data.models import Role
    from app.main import install_translator
    from app.services.container import open_archive
    from app.services.document_service import RecordMetadata
    from app.services.job_manager import JobManager
    from app.ui.common import UiContext, WaitDialog
    from app.ui.dialogs import (
        ChangePasswordDialog,
        ExportDialog,
        FirstRunDialog,
        LoginDialog,
        NoteDialog,
    )
    from app.ui.main_window import MainWindow
    from app.ui.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    app.setFont(QFont("Segoe UI", 9))  # Windows' own default; offscreen Qt picks another face
    apply_theme(app)
    install_translator(app, args.lang)
    width, height = (int(v) for v in args.size.lower().split("x"))
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    def shot(widget: QWidget, name: str) -> None:
        widget.show()
        for _ in range(3):
            app.processEvents()
        widget.grab().save(str(out / f"{name}.png"))
        print("saved", out / f"{name}.png")

    with tempfile.TemporaryDirectory(prefix="archivescan-screens-") as tmp:
        services = open_archive(Path(tmp) / "archive")
        shot(FirstRunDialog(services.auth, str(Path(tmp) / "archive")), "01-first-run")
        admin = services.auth.create_first_admin("admin", "Maria Santos", "Admin#2024pass")
        encoder = services.auth.create_user(admin, "encoder1", "Jose Reyes", Role.ENCODER,
                                            "Encoder#2024")
        reviewer = services.auth.create_user(admin, "reviewer1", "Ana Cruz", Role.REVIEWER,
                                             "Reviewer#2024")
        login = LoginDialog(services.auth)
        login.username.setText("encoder1")
        shot(login, "02-sign-in")

        ids: dict[str, int] = {}
        for sample, ref, title, office, kind, fate in RECORDS:
            record = services.documents.import_record(
                encoder, [SAMPLES / sample],
                RecordMetadata(ref_no=ref, title=title, office=office, doc_type=kind,
                               doc_date="2023-03-26", tags=["sample"]))
            ids[ref] = record.id
            if fate == "waiting":
                continue
            services.processing.process_record(record.id)
            if fate in ("approved", "returned"):
                services.documents.submit_for_review(encoder, record.id)
            if fate == "approved":
                services.documents.approve(reviewer, record.id)
            if fate == "returned":
                services.documents.return_with_note(
                    reviewer, record.id, "Please check the date in the second paragraph.")

        jobs = JobManager(services.processing, workers=1)
        ctx = UiContext(services=services, user=admin, jobs=jobs,
                        config=BootstrapConfig(archive_root=str(Path(tmp) / "archive")))
        window = MainWindow(ctx)
        window.resize(width, height)
        window.go("queue")
        queue = window.queue
        for row, record in enumerate(queue.model.records):
            if record.ref_no == "LCR-2020-0472":  # show a selected row and a live Open button
                queue.table.selectRow(row)
                queue.table.setFocus()
        shot(window, "03-work-queue")
        window.go("import")
        shot(window, "04-import")
        window.go("search")
        window.search.query.setText("certify")
        window.search.run_search()
        shot(window, "05-search")
        window.open_record(ids["BRGY-2023-0114"])
        shot(window, "06-review-letterhead")
        window.open_record(ids["TRS-2021-0032"])
        shot(window, "07-review-approved-table")
        window.open_record(ids["MO-2011-075"])
        shot(window, "08-review-returned")
        window.go("admin")
        shot(window, "09-admin-users")
        window.admin.tabs.setCurrentIndex(1)
        shot(window, "10-admin-audit")
        window.admin.tabs.setCurrentIndex(2)
        shot(window, "11-admin-system")
        window.go("settings")
        shot(window, "12-settings")

        shot(ExportDialog(services.exports.available_formats(), final=False, parent=window),
             "13-export")
        shot(NoteDialog(parent=window), "14-return-note")
        shot(ChangePasswordDialog(services.auth, admin, parent=window), "15-change-password")
        shot(WaitDialog(QCoreApplication.translate("ReviewEditor", "Export"),
                        QCoreApplication.translate(
                            "ReviewEditor",
                            "Making the old Word (.doc) file. This can take a minute."),
                        window), "16-export-wait")
        QTimer.singleShot(0, app.quit)
        window.close()
        jobs.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
