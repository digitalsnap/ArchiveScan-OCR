"""Import screen: pick scans, describe the record, copy into the archive and start OCR."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPersistentModelIndex,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.engine import imageio
from app.logsafe import describe
from app.services.errors import ServiceError
from app.services.licence_service import LicenceError
from app.ui.common import (
    QUICK_S,
    UiContext,
    hint,
    page_title,
    run_with_wait,
    section_title,
)
from app.ui.dialogs import make_primary
from app.ui.loupe import LightPanel, Loupe
from app.ui.messages import friendly_error, show_error
from app.ui.metadata_form import MetadataForm
from app.ui.previews import SLIDE
from app.ui.slides import SlideDelegate, SlideView
from app.ui.theme import NOTE_INK, OK_INK
from app.ui.wrap_row import WrapRow

Index = QModelIndex | QPersistentModelIndex
log = logging.getLogger(__name__)
FILE_KINDS = "*.jpg *.jpeg *.png *.tif *.tiff *.webp *.pdf"


class FileModel(QAbstractListModel):
    """The scan files about to be imported."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.files: list[imageio.ScanInfo] = []

    def show(self, files: list[imageio.ScanInfo]) -> None:
        """Replace the files."""
        self.beginResetModel()
        self.files = list(files)
        self.endResetModel()

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008
        """Number of files."""
        return 0 if parent.isValid() else len(self.files)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole):
        """Name, full path, or the file's facts."""
        if not 0 <= index.row() < len(self.files):
            return None
        info = self.files[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return info.path.name
        if role == Qt.ItemDataRole.ToolTipRole:
            return str(info.path)
        if role == Qt.ItemDataRole.UserRole:
            return info
        return None


class FileSlides(SlideDelegate):
    """A scan file as a slide: the top of its first page, name, pages, resolution."""

    title_lines = 1

    def __init__(self, ctx: UiContext) -> None:
        super().__init__()
        self.ctx = ctx

    def facts(self, info: imageio.ScanInfo) -> str:
        """Pages and resolution in one line."""
        dpi = self.tr("{n} DPI").format(n=info.dpi) if info.dpi else self.tr("DPI unknown")
        return self.tr("{n} page(s)").format(n=info.pages) + " · " + dpi

    def parts(self, index: Index) -> dict[str, object]:
        """Slide contents."""
        info: imageio.ScanInfo = index.data(Qt.ItemDataRole.UserRole)
        picture = self.ctx.previews.file_slide(info.path)
        failed = picture is None and self.ctx.previews.file_known(info.path)
        return {"picture": picture, "title": info.path.name, "small": self.facts(info),
                "note": self.tr("No picture of this file.") if failed else "",
                "status": self.tr("Low resolution") if info.low_dpi else self.tr("OK"),
                "colour": NOTE_INK if info.low_dpi else OK_INK,
                "mark": low_mark if info.low_dpi else ok_mark}


def low_mark(painter: QPainter, at: QPointF) -> None:
    """Ring: something to look at."""
    painter.setPen(QPen(QColor(NOTE_INK), 2.6))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(at, 4.2, 4.2)


def ok_mark(painter: QPainter, at: QPointF) -> None:
    """Filled square: nothing to do."""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(OK_INK))
    painter.drawRoundedRect(QRectF(at.x() - 5, at.y() - 5, 10, 10), 2, 2)


class ImportView(QWidget):
    """Choose files, fill in the details, import."""

    imported = Signal(list)  # record ids
    status_message = Signal(str)
    licence_refused = Signal()  # the trial or licence ended while the program was open

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.files: list[imageio.ScanInfo] = []
        self._shown: imageio.ScanInfo | None = None  # the file under the loupe
        self._spot = (0.5, 0.45)
        self.setAcceptDrops(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(page_title(self.tr("Import scans")))
        head.addWidget(hint(self.tr(
            "Add scanned pages (JPG, PNG, TIFF, WebP or PDF), or drag them here. The original "
            "files are copied into the archive and are never changed.")))
        self.watch_label = QLabel()
        self.watch_label.setObjectName("good")
        self.watch_label.setWordWrap(True)
        self.watch_label.hide()
        head.addWidget(self.watch_label)
        layout.addLayout(head)
        self.licence_note = QLabel()  # the trial or licence has ended: no new scans
        self.licence_note.setObjectName("note")
        self.licence_note.setWordWrap(True)
        self.licence_note.hide()
        layout.addWidget(self.licence_note)
        middle = QHBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(self._build_table_top(), 1)
        middle.addWidget(self._build_form())
        layout.addLayout(middle, 1)
        layout.addLayout(self._build_actions())
        ctx.previews.ready.connect(self._on_picture)
        self._refresh()

    # ----------------------------------------------------------------- building
    def _build_table_top(self) -> LightPanel:
        """The files as slides, and the one under the pointer in the loupe."""
        panel = LightPanel()
        column = QVBoxLayout(panel)
        column.setContentsMargins(10, 10, 10, 10)
        self.listed = QWidget()  # the slides and the loupe, once there are files
        row = QHBoxLayout(self.listed)
        row.setContentsMargins(0, 0, 0, 0)
        self.model = FileModel(self)
        self.slides = SlideView(FileSlides(self.ctx))
        self.slides.setAccessibleName(self.tr("Import scans"))
        self.slides.setModel(self.model)
        self.slides.looked_at.connect(self._look_at)
        self.slides.selectionModel().selectionChanged.connect(
            lambda *_: self.remove_button.setEnabled(
                self.slides.selectionModel().hasSelection()))
        self.slides.selectionModel().currentRowChanged.connect(
            lambda index, _old: self._look_at(index.row(), *self._spot))
        row.addWidget(self.slides, 1)
        glass = QVBoxLayout()
        self.loupe = Loupe()
        glass.addWidget(self.loupe, 1)
        self.file_name = QLabel()
        self.file_name.setObjectName("sectionTitle")
        self.file_name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        glass.addWidget(self.file_name)
        self.glass = QWidget()
        glass.setContentsMargins(0, 0, 0, 0)
        self.glass.setLayout(glass)
        row.addWidget(self.glass)
        self.body = QStackedWidget()
        self.body.addWidget(self.listed)
        column.addWidget(self.body, 1)

        self.empty = QWidget()  # shown while no file is listed
        inside = QVBoxLayout(self.empty)
        inside.addStretch(1)
        welcome = Loupe(250)
        welcome.clear(self.tr("Drag scans here, or add files."))
        inside.addWidget(welcome, 0, Qt.AlignmentFlag.AlignCenter)
        inside.addStretch(1)
        self.body.addWidget(self.empty)

        self.dpi_warning = QLabel(self.tr(
            "Some scans are below 250 DPI. Text on them may be read less accurately. If you "
            "can, scan those pages again at 300 DPI."))
        self.dpi_warning.setObjectName("warning")
        self.dpi_warning.setWordWrap(True)
        self.dpi_warning.hide()
        column.addWidget(self.dpi_warning)
        return panel

    def _build_form(self) -> QWidget:
        """How the files are filed, and the record's details."""
        card = QFrame()
        card.setObjectName("card")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(4, 4, 4, 4)
        body = QWidget()
        body.setObjectName("scrolled")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(5)
        layout.addWidget(section_title(self.tr("How should the files be filed?")))
        self.one_record = QRadioButton(self.tr("All files are pages of one record"))
        self.each_record = QRadioButton(self.tr("Each file is a separate record"))
        self.one_record.setChecked(True)
        group = QButtonGroup(self)
        for button in (self.one_record, self.each_record):
            group.addButton(button)
            layout.addWidget(button)
        layout.addSpacing(6)
        layout.addWidget(section_title(self.tr("Record details")))
        docs = self.ctx.services.documents
        self.form = MetadataForm({"doc_type": docs.known_values("doc_type"),
                                  "office": docs.known_values("office")}, narrow=True)
        self.form.language.setCurrentIndex(max(0, self.form.language.findData(
            self.ctx.services.settings.load().languages)))
        layout.addWidget(self.form)
        layout.addStretch(1)
        scroll = QScrollArea()  # a low screen or large text may not show it all
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        bar = scroll.verticalScrollBar().sizeHint().width()
        card.setFixedWidth(max(round(self.fontMetrics().averageCharWidth() * 52),
                               body.minimumSizeHint().width() + bar + 10))
        return card

    def _build_actions(self) -> WrapRow:
        actions = WrapRow()
        self.add_button = QPushButton(self.tr("Add files…"))
        self.add_button.clicked.connect(self.add_files_dialog)
        folder = QPushButton(self.tr("Add folder…"))
        folder.clicked.connect(self.add_folder_dialog)
        self.remove_button = QPushButton(self.tr("Remove selected"))
        self.remove_button.clicked.connect(self.remove_selected)
        self.clear_button = QPushButton(self.tr("Clear list"))
        self.clear_button.clicked.connect(self.clear_files)
        self.summary = QLabel()
        self.summary.setObjectName("hint")
        for widget in (self.add_button, folder, self.remove_button, self.clear_button,
                       self.summary):
            actions.addWidget(widget)
        actions.add_gap()
        self.import_button = make_primary(QPushButton(self.tr("Import and start reading")))
        self.import_button.clicked.connect(self.do_import)
        actions.addWidget(self.import_button)
        return actions

    def resizeEvent(self, event) -> None:
        """The loupe keeps to a part of the light table."""
        super().resizeEvent(event)
        self.glass.setFixedWidth(min(360, max(210, round(self.width() * 0.235))))
        self._aim()

    # ----------------------------------------------------------------- the loupe
    def _look_at(self, row: int, x: float, y: float) -> None:
        """Show a place of a file under the loupe."""
        if not 0 <= row < len(self.files):
            return
        self._spot = (x, y)
        self.slides.show_ring(row, x, y)
        info = self.files[row]
        if info is not self._shown:
            self._shown = info
            self.file_name.setText(self.file_name.fontMetrics().elidedText(
                info.path.name, Qt.TextElideMode.ElideMiddle, self.glass.width() - 8))
            self._show_file()
        else:
            self._aim()

    def _show_file(self) -> None:
        if self._shown is None:
            return
        page = self.ctx.previews.file_page(self._shown.path)
        if page is None:
            self.loupe.clear("")
            return
        self.loupe.set_picture(page)
        self._aim()

    def _aim(self) -> None:
        page = self.loupe.picture()
        if page is None:
            return
        self.loupe.zoom = 2 * self.loupe.glass_radius() / (0.42 * page.width())
        self.loupe.look_at(self._spot[0] * page.width(),
                           self._spot[1] * page.width() * SLIDE.height() / SLIDE.width())

    def _on_picture(self, kind: str, _record_id: int) -> None:
        if kind == "file":
            self.slides.viewport().update()
        elif kind == "page" and self.isVisible() and self._shown is not None \
                and self.loupe.picture() is None:
            self._show_file()

    def hideEvent(self, event) -> None:
        """Let the page picture go while another screen is shown."""
        super().hideEvent(event)
        self.loupe.set_picture(None)

    def showEvent(self, event) -> None:
        """Put the file back under the loupe."""
        super().showEvent(event)
        self._show_file()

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
        names, _ = QFileDialog.getOpenFileNames(self, self.tr("Add scans"), "", self.tr(
            "Scans ({kinds})").format(kinds=FILE_KINDS))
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
        known = {info.path for info in self.files}
        added, failed = run_with_wait(
            self, self.tr("Add scans"), self.tr("Looking at the files. Please wait."),
            lambda: self._inspect(paths, known), quick_s=QUICK_S)
        for info in added:
            self.ctx.previews.read_again(info.path)
        self.files.extend(added)
        problems = [friendly_error(exc) if isinstance(exc, ServiceError)
                    else f"{path.name}: {friendly_error(exc)}" for path, exc in failed]
        self._refresh()
        if problems:
            QMessageBox.warning(self, self.tr("Some files were not added"),
                                "\n\n".join(problems[:10]))

    def _inspect(self, paths: list[Path], known: set[Path]
                 ) -> tuple[list[imageio.ScanInfo], list[tuple[Path, Exception]]]:
        """(files that can be imported, files that cannot and why). Runs in the background:
        opening a large PDF, or files on a slow drive, takes seconds."""
        seen = {path.resolve() for path in known}
        added: list[imageio.ScanInfo] = []
        failed: list[tuple[Path, Exception]] = []
        for path in paths:
            if path.resolve() in seen:
                continue
            try:
                added += self.ctx.services.documents.inspect_files([path])
                seen.add(path.resolve())
            except ServiceError as exc:
                failed.append((path, exc))
            except Exception as exc:  # never fail silently (0.2.0 lost PDFs this way)
                log.error("Could not inspect a scan: %s", describe(exc))
                failed.append((path, exc))
        return added, failed

    def remove_selected(self) -> None:
        """Drop the selected rows from the list."""
        rows = sorted({i.row() for i in self.slides.selectedIndexes()}, reverse=True)
        for row in rows:
            del self.files[row]
        self._refresh()

    def clear_files(self) -> None:
        """Empty the list."""
        self.files.clear()
        self._refresh()

    def _refresh(self) -> None:
        if self.files != self.model.files:
            self.model.show(self.files)
        some = bool(self.files)
        self.body.setCurrentWidget(self.listed if some else self.empty)
        if self._shown not in self.files:
            self._shown = None
            self.loupe.set_picture(None)
        if not some:
            self.ctx.previews.forget_files()
        elif self._shown is None:
            self._look_at(0, 0.5, 0.45)
        else:
            self.slides.show_ring(self.files.index(self._shown), *self._spot)
        self.dpi_warning.setVisible(any(info.low_dpi for info in self.files))
        pages = sum(info.pages for info in self.files)
        self.summary.setText(self.tr("{files} file(s), {pages} page(s)").format(
            files=len(self.files), pages=pages) if some else "")
        self.remove_button.setEnabled(self.slides.selectionModel().hasSelection())
        self.clear_button.setEnabled(some)
        self.import_button.setEnabled(some and self.licence_note.isHidden())

    # ----------------------------------------------------------------- drag and drop
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accept dragged files."""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        """Add dropped files, and the scans inside dropped folders."""
        paths: list[Path] = []
        for url in event.mimeData().urls():
            if not url.isLocalFile():  # a link dragged from a browser
                continue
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
        docs, user = self.ctx.services.documents, self.ctx.user
        each = self.each_record.isChecked()
        try:
            records = run_with_wait(
                self, self.tr("Import"), self.tr(
                    "Copying the scans into the archive and checking each copy. Please wait."),
                lambda: docs.import_each(user, paths, meta) if each
                else [docs.import_record(user, paths, meta)], quick_s=QUICK_S)
        except (ServiceError, OSError) as exc:
            # With "one record per file" earlier files may already be in; start reading them.
            if self.ctx.jobs.enqueue_pending():
                self.imported.emit([])
            if isinstance(exc, LicenceError):  # it ended while the program was open
                self.licence_refused.emit()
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
