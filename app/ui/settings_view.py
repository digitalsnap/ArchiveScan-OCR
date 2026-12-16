"""Settings (Administrator): OCR options for the archive and this computer's choices."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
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
from app.ui.clean_sample import STEPS
from app.ui.common import UiContext, hint, page_title, scrolling, section_title
from app.ui.controls import Switch
from app.ui.dialogs import make_primary
from app.ui.loupe import LightPanel, Loupe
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
        outer.setSpacing(12)
        head = QHBoxLayout()
        head.addWidget(page_title(self.tr("Settings")), 1)
        revert = QPushButton(self.tr("Undo changes"))
        revert.clicked.connect(self.load)
        save = make_primary(QPushButton(self.tr("Save settings")))
        save.clicked.connect(self.save)
        head.addWidget(revert)
        head.addWidget(save)
        outer.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(16)
        self._names = QVBoxLayout()
        self._names.setSpacing(4)
        self._group = QButtonGroup(self)
        self.pages = QStackedWidget()
        self._add_section(self.tr("Reading text"), self._build_reading())
        self._add_section(self.tr("Scan clean-up"), self._build_cleanup())
        self._add_section(self.tr("Automatic correction"), self._build_correction())
        self._add_section(self.tr("Office word list"), self._build_words())
        self._add_section(self.tr("Redacted copies"), self._build_redacted())
        self._add_section(self.tr("This computer"), self._build_machine())
        self._group.idClicked.connect(self.pages.setCurrentIndex)
        self._group.button(0).setChecked(True)
        self._names.addStretch(1)
        names = QWidget()
        names.setLayout(self._names)
        names.setFixedWidth(round(self.fontMetrics().averageCharWidth() * 31))
        self._names.setContentsMargins(0, 0, 0, 0)
        body.addWidget(names)
        body.addWidget(self.pages, 1)
        outer.addLayout(body, 1)
        for field in (self.languages, self.threshold, self.workers, self.ai_cores,
                      self.ui_language):  # short values need no wide fields
            field.setMaximumWidth(280)
        ctx.previews.ready.connect(self._on_picture)
        self.load()

    # ----------------------------------------------------------------- building
    def _add_section(self, name: str, page: QWidget) -> None:
        """One name in the list at the left, and its settings on a card."""
        button = QPushButton(name)
        button.setObjectName("section")
        button.setCheckable(True)
        self._group.addButton(button, self.pages.count())
        self._names.addWidget(button)
        self.pages.addWidget(page)

    def _page(self, title: str, note: str = "") -> tuple[QWidget, QVBoxLayout]:
        """An empty card that scrolls when a low screen cannot show it all."""
        card = QFrame()
        card.setObjectName("card")
        frame = QVBoxLayout(card)
        frame.setContentsMargins(4, 4, 4, 4)
        body = QWidget()
        body.setObjectName("scrolled")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(8)
        layout.addWidget(section_title(title))
        if note:
            layout.addWidget(hint(note))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        frame.addWidget(scroll)
        return card, layout

    @staticmethod
    def _form(layout: QVBoxLayout) -> QFormLayout:
        form = QFormLayout()
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(10)
        layout.addLayout(form)
        return form

    def _build_reading(self) -> QWidget:
        card, layout = self._page(
            self.tr("Reading text"), self.tr("For every computer that uses this archive."))
        form = self._form(layout)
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
        self.energy_saver = Switch(self.tr(
            "Energy saver: read one record at a time (for older or battery-powered computers)"))
        self.energy_saver.toggled.connect(lambda on: self.workers.setEnabled(not on))
        layout.addWidget(self.energy_saver)
        layout.addStretch(1)
        return card

    def _build_cleanup(self) -> QWidget:
        """The clean-up steps, with what they do to a sample page."""
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        card, layout = self._page(
            self.tr("Scan clean-up"),
            self.tr("Before the text is read. For every computer that uses this archive."))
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
            if key in STEPS:
                box.toggled.connect(self._show_sample)
            layout.addWidget(box)
        layout.addStretch(1)
        row.addWidget(card, 1)
        row.addWidget(self._build_sample())
        return page

    def _build_sample(self) -> LightPanel:
        """A sample page as scanned and as it is read, under two loupes."""
        panel = LightPanel()
        panel.setFixedWidth(300)
        frame = QVBoxLayout(panel)
        frame.setContentsMargins(4, 4, 4, 4)
        scroll, column = scrolling((8, 8, 8, 8), 4)
        frame.addWidget(scroll)
        self.before, self.after = Loupe(190), Loupe(190)
        for loupe, text in ((self.before, self.tr("As scanned")),
                            (self.after, self.tr("As it is read"))):
            column.addWidget(loupe, 0, Qt.AlignmentFlag.AlignHCenter)
            label = section_title(text)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(label)
        note = hint(self.tr("A sample page, to show straightening, specks, faded text and "
                            "black and white."))
        note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(note)
        column.addStretch(1)
        return panel

    def _build_correction(self) -> QWidget:
        card, layout = self._page(
            self.tr("Automatic correction"),
            self.tr("For every computer that uses this archive."))
        self.auto_correct = Switch(self.tr(
            "Correct unsure words automatically after reading, then send records for approval"))
        self.ai_model = Switch(self.tr("Use the language model when more than one word fits"))
        self.ai_cores = QSpinBox()
        self.ai_cores.setRange(0, MAX_AI_CORES)
        self.ai_cores.setSpecialValueText(self.tr("Automatic"))
        self.ai_cores.setToolTip(self.tr(
            "Automatic uses all processor cores but one, at most 4. Fewer cores leave the "
            "computer quicker for other work, but correction takes longer."))
        self.auto_correct.toggled.connect(self._update_correction)
        self.ai_model.toggled.connect(self._update_correction)
        layout.addWidget(self.auto_correct)
        layout.addWidget(self.ai_model)
        self._form(layout).addRow(self.tr("Processor cores for the language model"),
                                  self.ai_cores)
        layout.addWidget(hint(self.tr(
            "The language model needs the AI correction pack and is not used on computers "
            "with less than 6 GB of memory. Switching automatic correction off applies to "
            "records read after that. The approver sees every automatic change before "
            "approving.")))
        layout.addStretch(1)
        return card

    def _build_words(self) -> QWidget:
        card, layout = self._page(self.tr("Office word list"), self.tr(
            "Names of barangays, streets, offices and people, and other words your records use "
            "often: one per line. Automatic correction then prefers them over similar words "
            "it was unsure of."))
        self.office_words, self.office_count = self._list_box(layout)
        self.office_words.setAccessibleName(self.tr("Office word list"))
        return card

    def _build_redacted(self) -> QWidget:
        card, layout = self._page(self.tr("Redacted copies"), self.tr(
            "Names and other words to black out when a redacted copy is made: one per line. "
            "ID numbers, phone numbers and e-mail addresses are found without a list."))
        self.redact_terms, self.redact_count = self._list_box(layout)
        self.redact_terms.setAccessibleName(self.tr("Redacted copies"))
        return card

    def _build_machine(self) -> QWidget:
        card, layout = self._page(self.tr("This computer"))
        form = self._form(layout)
        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)
        self.archive_root = QLineEdit()
        self.archive_root.setAccessibleName(self.tr("Archive folder"))
        browse = QPushButton(self.tr("Browse…"))
        browse.clicked.connect(self._browse)
        folder_row.addWidget(self.archive_root, 1)
        folder_row.addWidget(browse)
        form.addRow(self.tr("Archive folder"), folder_row)
        self.ui_language = QComboBox()
        for code, name in UI_LANGUAGES:
            self.ui_language.addItem(name, code)
        form.addRow(self.tr("Display language"), self.ui_language)
        form.addRow("", hint(self.tr(
            "Changes to the archive folder or display language take effect after ArchiveScan "
            "OCR is restarted.")))
        scanner_row = QHBoxLayout()
        scanner_row.setSpacing(8)
        self.watch_folder = QLineEdit()
        self.watch_folder.setAccessibleName(self.tr("Scanner folder"))
        self.watch_folder.setPlaceholderText(self.tr("Not watching a folder"))
        scanner_browse = QPushButton(self.tr("Browse…"))
        scanner_browse.clicked.connect(self._browse_scanner)
        scanner_clear = QPushButton(self.tr("Clear"))
        scanner_clear.clicked.connect(self.watch_folder.clear)
        scanner_row.addWidget(self.watch_folder, 1)
        scanner_row.addWidget(scanner_browse)
        scanner_row.addWidget(scanner_clear)
        form.addRow(self.tr("Scanner folder"), scanner_row)
        form.addRow("", hint(self.tr(
            "New scans saved to this folder are imported one record per file while someone "
            "is signed in, then moved to its Imported folder.")))
        layout.addStretch(1)
        return card

    # ----------------------------------------------------------------- the sample page
    def _show_sample(self) -> None:
        """The same place of the sample page before and after the chosen steps."""
        if not self.isVisible():
            return
        steps = frozenset(key for key in STEPS if self.toggles[key].isChecked())
        previews = self.ctx.previews
        for loupe, picture in ((self.before, previews.sample(None)),
                               (self.after, previews.sample(steps))):
            if picture is not None:  # until then the older one stays
                loupe.set_picture(picture, 0.5)
                loupe.look_at(picture.width() * 0.5, picture.height() * 0.3)

    def _on_picture(self, kind: str, _record_id: int) -> None:
        if kind == "sample":
            self._show_sample()

    def showEvent(self, event) -> None:
        """Make the sample once the screen is looked at."""
        super().showEvent(event)
        self._show_sample()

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
        layout.addWidget(box, 1)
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
