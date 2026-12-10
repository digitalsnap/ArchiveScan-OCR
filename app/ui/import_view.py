"""Import screen: pick scans, describe the record, copy into the archive and start OCR."""

from __future__ import annotations

import logging
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.engine import imageio
from app.services.errors import ServiceError
from app.ui.common import UiContext, busy, hint, page_title, ruled_table
from app.ui.dialogs import make_primary
from app.ui.messages import friendly_error, show_error
from app.ui.metadata_form import MetadataForm

log = logging.getLogger(__name__)
FILE_FILTER = "Scans (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.pdf)"


def _log_unexpected(exc: BaseException) -> None:
    """Error type and the code line it came from; not its text, which can hold a file name."""
    frames = traceback.extract_tb(exc.__traceback__)
    where = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else "?"
    log.error("Could not inspect a scan: %s at %s", type(exc).__name__, where)


class ImportView(QWidget):
    """Choose files, fill in the details, import."""

    imported = Signal(list)  # record ids
    status_message = Signal(str)

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.files: list[imageio.ScanInfo] = []
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.addWidget(page_title(self.tr("Import scans")))
        layout.addWidget(hint(self.tr(
            "Add scanned pages (JPG, PNG, TIFF, WebP or PDF), or drag them here. The original "
            "files are copied into the archive and are never changed.")))
        self.watch_label = hint("")
        self.watch_label.hide()
        layout.addWidget(self.watch_label)
        self.licence_note = QLabel()  # the trial or licence has ended: no new scans
        self.licence_note.setObjectName("note")
        self.licence_note.setWordWrap(True)
        self.licence_note.hide()
        layout.addWidget(self.licence_note)

        buttons = QHBoxLayout()
        for text, slot in ((self.tr("Add files…"), self.add_files_dialog),
                           (self.tr("Add folder…"), self.add_folder_dialog),
                           (self.tr("Remove selected"), self.remove_selected),
                           (self.tr("Clear list"), self.clear_files)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([self.tr("File"), self.tr("Pages"), self.tr("DPI"),
                                              self.tr("Check")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        ruled_table(self.table)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)

        self.dpi_warning = QLabel(self.tr(
            "Some scans are below 250 DPI. Text on them may be read less accurately. If you "
            "can, scan those pages again at 300 DPI."))
        self.dpi_warning.setObjectName("warning")
        self.dpi_warning.setWordWrap(True)
        self.dpi_warning.hide()
        layout.addWidget(self.dpi_warning)

        mode_box = QGroupBox(self.tr("How should the files be filed?"))
        mode_layout = QVBoxLayout(mode_box)
        self.one_record = QRadioButton(self.tr("All files are pages of one record"))
        self.each_record = QRadioButton(self.tr("Each file is a separate record"))
        self.one_record.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.one_record)
        group.addButton(self.each_record)
        mode_layout.addWidget(self.one_record)
        mode_layout.addWidget(self.each_record)
        layout.addWidget(mode_box)

        details_box = QGroupBox(self.tr("Record details"))
        details_layout = QVBoxLayout(details_box)
        docs = ctx.services.documents
        self.form = MetadataForm({"doc_type": docs.known_values("doc_type"),
                                  "office": docs.known_values("office")})
        self.form.language.setCurrentIndex(
            max(0, self.form.language.findData(ctx.services.settings.load().languages)))
        details_layout.addWidget(self.form)
        layout.addWidget(details_box)

        actions = QHBoxLayout()
        self.summary = QLabel()
        actions.addWidget(self.summary, 1)
        self.import_button = make_primary(QPushButton(self.tr("Import and start reading")))
        self.import_button.clicked.connect(self.do_import)
        actions.addWidget(self.import_button)
        layout.addLayout(actions)
        self._refresh()

    # ----------------------------------------------------------------- files
    def show_licence(self, text: str) -> None:
        """Say why new scans cannot be imported now ("": they can)."""
        self.licence_note.setText(text)
        self.licence_note.setVisible(bool(text))
        self._refresh()

    def show_watch(self, folder: Path | None) -> None:
        """Say which scanner folder this computer imports from (None: none)."""
        self.watch_label.setText(self.tr(
            "Watching the scanner folder {folder}: new scans there are imported and read, "
            "then moved to its Imported folder.").format(folder=folder) if folder else "")
        self.watch_label.setVisible(folder is not None)

    def add_files_dialog(self) -> None:
        """Pick scan files."""
        names, _ = QFileDialog.getOpenFileNames(self, self.tr("Add scans"), "", FILE_FILTER)
        self.add_paths([Path(n) for n in names])

    def add_folder_dialog(self) -> None:
        """Add every scan in a folder (not its subfolders), sorted by name."""
        folder = QFileDialog.getExistingDirectory(self, self.tr("Add a folder of scans"))
        if folder:
            paths = sorted((p for p in Path(folder).iterdir()
                            if p.is_file() and imageio.is_supported(p)),
                           key=lambda p: p.name.lower())
            if not paths:
                QMessageBox.information(self, self.tr("Add folder"),
                                        self.tr("There are no scans in that folder."))
            self.add_paths(paths)

    def add_paths(self, paths: list[Path]) -> None:
        """Inspect and list files; unreadable ones are reported and skipped."""
        known = {info.path.resolve() for info in self.files}
        problems: list[str] = []
        with busy():
            for path in paths:
                if path.resolve() in known:
                    continue
                try:
                    self.files.extend(self.ctx.services.documents.inspect_files([path]))
                    known.add(path.resolve())
                except ServiceError as exc:
                    problems.append(friendly_error(exc))
                except Exception as exc:  # never fail silently (0.2.0 lost PDFs this way)
                    _log_unexpected(exc)
                    problems.append(f"{path.name}: {friendly_error(exc)}")
        self._refresh()
        if problems:
            QMessageBox.warning(self, self.tr("Some files were not added"),
                                "\n\n".join(problems[:10]))

    def remove_selected(self) -> None:
        """Drop the selected rows from the list."""
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for row in rows:
            del self.files[row]
        self._refresh()

    def clear_files(self) -> None:
        """Empty the list."""
        self.files.clear()
        self._refresh()

    def _refresh(self) -> None:
        self.table.setRowCount(len(self.files))
        for row, info in enumerate(self.files):
            self.table.setItem(row, 0, QTableWidgetItem(info.path.name))
            self.table.item(row, 0).setToolTip(str(info.path))
            pages = QTableWidgetItem(str(info.pages))
            pages.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 1, pages)
            dpi = QTableWidgetItem(str(info.dpi) if info.dpi else self.tr("unknown"))
            dpi.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 2, dpi)
            check = QTableWidgetItem(self.tr("Low resolution") if info.low_dpi else self.tr("OK"))
            if info.low_dpi:
                check.setForeground(Qt.GlobalColor.darkRed)
            self.table.setItem(row, 3, check)
        self.dpi_warning.setVisible(any(info.low_dpi for info in self.files))
        pages = sum(info.pages for info in self.files)
        self.summary.setText(self.tr("{files} file(s), {pages} page(s)").format(
            files=len(self.files), pages=pages) if self.files else "")
        self.import_button.setEnabled(bool(self.files) and self.licence_note.isHidden())

    # ----------------------------------------------------------------- drag and drop
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accept dragged files."""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        """Add dropped files, and the scans inside dropped folders."""
        paths: list[Path] = []
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if path.is_dir():
                paths += sorted((p for p in path.iterdir()
                                 if p.is_file() and imageio.is_supported(p)),
                                key=lambda p: p.name.lower())
            elif path.is_file():
                paths.append(path)
        self.add_paths(paths)
        event.acceptProposedAction()

    # ----------------------------------------------------------------- import
    def do_import(self) -> None:
        """Copy the files into the archive and queue them for reading."""
        if not self.files:
            return
        paths = [info.path for info in self.files]
        meta = self.form.metadata()
        docs = self.ctx.services.documents
        try:
            with busy():
                if self.each_record.isChecked():
                    records = docs.import_each(self.ctx.user, paths, meta)
                else:
                    records = [docs.import_record(self.ctx.user, paths, meta)]
        except (ServiceError, OSError) as exc:
            # With "one record per file" earlier files may already be in; start reading them.
            if self.ctx.jobs.enqueue_pending():
                self.imported.emit([])
            show_error(self, exc, self.tr("Import"))
            return
        ids = [r.id for r in records]
        self.ctx.jobs.enqueue(ids)
        self.files.clear()
        self.form.reset(keep=True)
        self._refresh()
        refs = ", ".join(r.ref_no for r in records[:5]) + (" …" if len(records) > 5 else "")
        self.status_message.emit(self.tr("Imported {refs}. Reading has started.").format(
            refs=refs))
        self.imported.emit(ids)
