"""Settings (Administrator): OCR options for the archive and this computer's choices."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.services.errors import ServiceError
from app.services.folder_watch import check_folder
from app.services.settings_service import (
    MAX_AI_CORES,
    MAX_LIST_LINES,
    MAX_WORKERS,
    AppSettings,
    clean_lines,
)
from app.ui.common import UiContext, hint, page_title
from app.ui.dialogs import make_primary
from app.ui.messages import show_error
from app.ui.metadata_form import fill_language_combo

UI_LANGUAGES = (("en", "English"), ("fil", "Filipino"))


class SettingsView(QWidget):
    """Edit :class:`AppSettings` plus the archive folder and display language."""

    status_message = Signal(str)
    watch_folder_changed = Signal()  # the scanner folder of this computer changed

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.addWidget(page_title(self.tr("Settings")))
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 8, 0)

        reading = QGroupBox(self.tr("Reading text (all computers using this archive)"))
        form = QFormLayout(reading)
        self.languages = QComboBox()
        form.addRow(self.tr("Default language of documents"), self.languages)
        self.threshold = QSpinBox()
        self.threshold.setRange(0, 100)
        self.threshold.setSuffix(" %")
        self.threshold.setToolTip(self.tr("Words read with less confidence than this are "
                                          "highlighted for checking."))
        form.addRow(self.tr("Highlight words below"), self.threshold)
        self.workers = QSpinBox()
        self.workers.setRange(1, MAX_WORKERS)
        form.addRow(self.tr("Records read at the same time"), self.workers)
        self.energy_saver = QCheckBox(self.tr(
            "Energy saver: read one record at a time (for older or battery-powered computers)"))
        self.energy_saver.toggled.connect(lambda on: self.workers.setEnabled(not on))
        form.addRow("", self.energy_saver)
        layout.addWidget(reading)

        cleanup = QGroupBox(self.tr("Scan clean-up before reading"))
        cleanup_layout = QVBoxLayout(cleanup)
        self.toggles: dict[str, QCheckBox] = {}
        for key, text in (
                ("auto_rotate", self.tr("Turn pages that are sideways or upside down")),
                ("find_paper", self.tr(
                    "Phone photos: find the page and cut away what is around it")),
                ("deskew", self.tr("Straighten slightly tilted pages")),
                ("crop_borders", self.tr("Cut off dark scanner borders")),
                ("denoise", self.tr("Remove small specks")),
                ("contrast", self.tr("Improve faded text")),
                ("threshold", self.tr("Convert to black and white for reading")),
                ("skip_blank", self.tr("Skip blank pages (backs of two-sided scans)")),
                ("detect_tables", self.tr("Find tables with ruled lines")),
                ("clean_forms", self.tr(
                    "Forms: skip dotted fill-in lines and read headings on dark bars")),
                ("copy_pictures", self.tr(
                    "Copy logos, seals and pictures into the Word file"))):
            box = QCheckBox(text)
            self.toggles[key] = box
            cleanup_layout.addWidget(box)
        layout.addWidget(cleanup)

        correction = QGroupBox(self.tr("Automatic correction (all computers using this archive)"))
        correction_form = QFormLayout(correction)
        self.auto_correct = QCheckBox(self.tr(
            "Correct unsure words automatically after reading, then send records for approval"))
        self.ai_model = QCheckBox(self.tr("Use the language model when more than one word fits"))
        self.ai_cores = QSpinBox()
        self.ai_cores.setRange(0, MAX_AI_CORES)
        self.ai_cores.setSpecialValueText(self.tr("Automatic"))
        self.ai_cores.setToolTip(self.tr(
            "Automatic uses all processor cores but one, at most 4. Fewer cores leave the "
            "computer quicker for other work, but correction takes longer."))
        self.auto_correct.toggled.connect(self._update_correction)
        self.ai_model.toggled.connect(self._update_correction)
        correction_form.addRow("", self.auto_correct)
        correction_form.addRow("", self.ai_model)
        correction_form.addRow(self.tr("Processor cores for the language model"), self.ai_cores)
        correction_form.addRow("", hint(self.tr(
            "The language model needs the AI correction pack and is not used on computers "
            "with less than 6 GB of memory. Switching automatic correction off applies to "
            "records read after that. The approver sees every automatic change before "
            "approving.")))
        layout.addWidget(correction)

        words = QGroupBox(self.tr("Office word list (all computers using this archive)"))
        words_layout = QVBoxLayout(words)
        words_layout.addWidget(hint(self.tr(
            "Names of barangays, streets, offices and people, and other words your records use "
            "often: one per line. Automatic correction then prefers them over similar words "
            "it was unsure of.")))
        self.office_words, self.office_count = self._list_box(words_layout)
        layout.addWidget(words)

        redact = QGroupBox(self.tr("Redacted copies (all computers using this archive)"))
        redact_layout = QVBoxLayout(redact)
        redact_layout.addWidget(hint(self.tr(
            "Names and other words to black out when a redacted copy is made: one per line. "
            "ID numbers, phone numbers and e-mail addresses are found without a list.")))
        self.redact_terms, self.redact_count = self._list_box(redact_layout)
        layout.addWidget(redact)

        machine = QGroupBox(self.tr("This computer"))
        machine_form = QFormLayout(machine)
        folder_row = QHBoxLayout()
        self.archive_root = QLineEdit()
        browse = QPushButton(self.tr("Browse…"))
        browse.clicked.connect(self._browse)
        folder_row.addWidget(self.archive_root, 1)
        folder_row.addWidget(browse)
        machine_form.addRow(self.tr("Archive folder"), folder_row)
        self.ui_language = QComboBox()
        for code, name in UI_LANGUAGES:
            self.ui_language.addItem(name, code)
        machine_form.addRow(self.tr("Display language"), self.ui_language)
        scanner_row = QHBoxLayout()
        self.watch_folder = QLineEdit()
        self.watch_folder.setPlaceholderText(self.tr("Not watching a folder"))
        scanner_browse = QPushButton(self.tr("Browse…"))
        scanner_browse.clicked.connect(self._browse_scanner)
        scanner_clear = QPushButton(self.tr("Clear"))
        scanner_clear.clicked.connect(self.watch_folder.clear)
        scanner_row.addWidget(self.watch_folder, 1)
        scanner_row.addWidget(scanner_browse)
        scanner_row.addWidget(scanner_clear)
        machine_form.addRow(self.tr("Scanner folder"), scanner_row)
        machine_form.addRow("", hint(self.tr(
            "New scans saved to this folder are imported one record per file while someone "
            "is signed in, then moved to its Imported folder.")))
        machine_form.addRow("", hint(self.tr(
            "Changes to the archive folder or display language take effect after ArchiveScan "
            "OCR is restarted.")))
        layout.addWidget(machine)
        layout.addStretch(1)
        scroll = QScrollArea()  # small office screens (1366 x 768) cannot show it all
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll, 1)

        bar = QHBoxLayout()
        bar.addStretch(1)
        revert = QPushButton(self.tr("Undo changes"))
        revert.clicked.connect(self.load)
        save = make_primary(QPushButton(self.tr("Save settings")))
        save.clicked.connect(self.save)
        bar.addWidget(revert)
        bar.addWidget(save)
        outer.addLayout(bar)
        self.load()

    def _list_box(self, layout: QVBoxLayout) -> tuple[QPlainTextEdit, QLabel]:
        """A one-entry-per-line list with its count and "Add from a text file…"."""
        box = QPlainTextEdit()
        box.setMinimumHeight(110)
        box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        count = QLabel()
        count.setObjectName("hint")
        box.textChanged.connect(lambda: count.setText(self.tr("{n} entries").format(
            n=len(clean_lines(box.toPlainText().splitlines())))))
        add = QPushButton(self.tr("Add from a text file…"))
        add.clicked.connect(lambda: self._add_from_file(box))
        row = QHBoxLayout()
        row.addWidget(count, 1)
        row.addWidget(add)
        layout.addWidget(box)
        layout.addLayout(row)
        return box, count

    def _add_from_file(self, box: QPlainTextEdit) -> None:
        name, _ = QFileDialog.getOpenFileName(self, self.tr("Add from a text file"), "",
                                              self.tr("Text files (*.txt *.csv)"))
        if not name:
            return
        try:
            raw = Path(name).read_bytes()
        except OSError as exc:
            show_error(self, exc)
            return
        for encoding in ("utf-8-sig", "utf-16", "cp1252"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", errors="replace")
        lines = [cell for line in text.splitlines() for cell in line.split(",")]
        merged = clean_lines(box.toPlainText().splitlines() + lines)[:MAX_LIST_LINES]
        box.setPlainText("\n".join(merged))

    def _update_correction(self) -> None:
        on = self.auto_correct.isChecked()
        self.ai_model.setEnabled(on)
        self.ai_cores.setEnabled(on and self.ai_model.isChecked())

    def load(self) -> None:
        """Show the stored values."""
        settings = self.ctx.services.settings.load()
        fill_language_combo(self.languages, settings.languages)
        self.threshold.setValue(settings.confidence_threshold)
        self.workers.setValue(settings.workers)
        self.energy_saver.setChecked(settings.energy_saver)
        self.workers.setEnabled(not settings.energy_saver)
        for key, box in self.toggles.items():
            box.setChecked(bool(getattr(settings, key)))
        self.auto_correct.setChecked(settings.auto_correct)
        self.ai_model.setChecked(settings.ai_model)
        self.ai_cores.setValue(settings.ai_cores)
        self._update_correction()
        self.load_lists(settings)
        self.archive_root.setText(self.ctx.config.archive_root)
        self.watch_folder.setText(self.ctx.config.watch_folder)
        self.ui_language.setCurrentIndex(max(0, self.ui_language.findData(
            self.ctx.config.ui_language)))

    def current(self) -> AppSettings:
        """Values in the form."""
        return AppSettings(languages=self.languages.currentData() or "eng+fil",
                           confidence_threshold=self.threshold.value(),
                           workers=self.workers.value(),
                           energy_saver=self.energy_saver.isChecked(),
                           auto_correct=self.auto_correct.isChecked(),
                           ai_model=self.ai_model.isChecked(), ai_cores=self.ai_cores.value(),
                           office_words=self.office_words.toPlainText().splitlines(),
                           redact_terms=self.redact_terms.toPlainText().splitlines(),
                           **{k: b.isChecked() for k, b in self.toggles.items()})

    def load_lists(self, settings: AppSettings) -> None:
        """Show the lists as stored (trimmed, without repeats)."""
        self.office_words.setPlainText("\n".join(settings.office_words))
        self.redact_terms.setPlainText("\n".join(settings.redact_terms))

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self.tr("Choose the archive folder"),
                                                  self.archive_root.text())
        if folder:
            self.archive_root.setText(str(Path(folder)))

    def _browse_scanner(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, self.tr("Choose the scanner folder"),
                                                  self.watch_folder.text())
        if folder:
            self.watch_folder.setText(str(Path(folder)))

    def save(self) -> bool:
        """Store the settings; the worker count and scanner folder apply at once."""
        config = self.ctx.config
        try:
            watch = check_folder(self.watch_folder.text(), config.archive_path)
            saved = self.ctx.services.settings.save(self.ctx.user, self.current())
        except ServiceError as exc:
            show_error(self, exc)
            return False
        self.ctx.jobs.set_workers(saved.effective_workers)
        self.ctx.jobs.wake_correction()
        self.load_lists(saved)
        watch_text = str(watch) if watch else ""
        watch_changed = watch_text != config.watch_folder
        root = self.archive_root.text().strip()
        language = self.ui_language.currentData()
        restart = (bool(root) and Path(root) != config.archive_path) or \
            language != config.ui_language
        if restart or watch_changed:
            config.archive_root = root or config.archive_root
            config.ui_language = language
            config.watch_folder = watch_text
            try:
                config.save()
            except OSError as exc:
                show_error(self, exc)
                return False
            self.watch_folder.setText(watch_text)
        if watch_changed:
            self.watch_folder_changed.emit()
        if restart:
            QMessageBox.information(self, self.tr("Settings"), self.tr(
                "Settings saved. Restart ArchiveScan OCR to use the new archive folder or "
                "display language."))
        self.status_message.emit(self.tr("Settings saved."))
        return True
