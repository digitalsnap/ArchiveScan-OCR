"""Record details form shared by the Import and Review screens."""

from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, QDate
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QWidget,
)

from app.data.models import Record, split_tags
from app.services.document_service import RecordMetadata

CTX = "Metadata"

DOC_TYPES = [
    QT_TRANSLATE_NOOP("Metadata", "Ordinance"),
    QT_TRANSLATE_NOOP("Metadata", "Resolution"),
    QT_TRANSLATE_NOOP("Metadata", "Executive order"),
    QT_TRANSLATE_NOOP("Metadata", "Memorandum"),
    QT_TRANSLATE_NOOP("Metadata", "Certificate"),
    QT_TRANSLATE_NOOP("Metadata", "Letter"),
    QT_TRANSLATE_NOOP("Metadata", "Minutes of meeting"),
    QT_TRANSLATE_NOOP("Metadata", "Contract or agreement"),
    QT_TRANSLATE_NOOP("Metadata", "Permit or clearance"),
    QT_TRANSLATE_NOOP("Metadata", "Report"),
]

OFFICES = [
    QT_TRANSLATE_NOOP("Metadata", "Office of the Mayor"),
    QT_TRANSLATE_NOOP("Metadata", "Sangguniang Bayan"),
    QT_TRANSLATE_NOOP("Metadata", "Civil Registrar"),
    QT_TRANSLATE_NOOP("Metadata", "Treasurer's Office"),
    QT_TRANSLATE_NOOP("Metadata", "Assessor's Office"),
    QT_TRANSLATE_NOOP("Metadata", "Engineering Office"),
    QT_TRANSLATE_NOOP("Metadata", "Health Office"),
    QT_TRANSLATE_NOOP("Metadata", "Social Welfare Office"),
    QT_TRANSLATE_NOOP("Metadata", "Records Office"),
]

LANGUAGES = [
    ("eng+fil", QT_TRANSLATE_NOOP("Metadata", "English and Filipino")),
    ("fil+eng", QT_TRANSLATE_NOOP("Metadata", "Filipino and English")),
    ("ceb+eng", QT_TRANSLATE_NOOP("Metadata", "Cebuano and English")),
    ("eng", QT_TRANSLATE_NOOP("Metadata", "English only")),
    ("fil", QT_TRANSLATE_NOOP("Metadata", "Filipino only")),
    ("ceb", QT_TRANSLATE_NOOP("Metadata", "Cebuano only")),
]


def _tr(text: str) -> str:
    return QCoreApplication.translate(CTX, text)


def fill_language_combo(combo: QComboBox, current: str = "eng+fil") -> None:
    """Language choices for OCR; an unusual stored code is kept as its own entry."""
    combo.clear()
    for code, label in LANGUAGES:
        combo.addItem(_tr(label), code)
    index = combo.findData(current)
    if index < 0:
        combo.addItem(current, current)
        index = combo.count() - 1
    combo.setCurrentIndex(index)


class MetadataForm(QWidget):
    """Reference number, title, type, office, date, tags and language. ``narrow``: names
    above the fields and short fields side by side, for a card beside the scans."""

    def __init__(self, suggestions: dict[str, list[str]] | None = None,
                 auto_ref: bool = True, parent: QWidget | None = None,
                 narrow: bool = False) -> None:
        super().__init__(parent)
        self._shown: RecordMetadata | None = None  # the record's values as last shown
        suggestions = suggestions or {}
        self.ref_no = QLineEdit()
        self.ref_no.setMaxLength(100)
        if auto_ref:
            self.ref_no.setPlaceholderText(self.tr("Leave blank to number automatically"))
        self.title = QLineEdit()
        self.title.setMaxLength(500)
        self.doc_type = self._combo(DOC_TYPES, suggestions.get("doc_type", []))
        self.office = self._combo(OFFICES, suggestions.get("office", []))
        self.date_known = QCheckBox(self.tr("Known"))
        self.date = QDateEdit(QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy-MM-dd")
        self.date.setEnabled(False)
        self.date_known.toggled.connect(self.date.setEnabled)
        date_row = QHBoxLayout()
        date_row.addWidget(self.date_known)
        date_row.addWidget(self.date, 1)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText(self.tr("Separate tags with commas"))
        self.language = QComboBox()
        self.language.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.language.setMinimumContentsLength(10)
        fill_language_combo(self.language)
        rows = [(self.tr("Reference no."), self.ref_no), (self.tr("Title"), self.title),
                (self.tr("Document type"), self.doc_type), (self.tr("Office"), self.office),
                (self.tr("Document date"), date_row), (self.tr("Tags"), self.tags),
                (self.tr("Language of the text"), self.language)]
        if narrow:
            self._lay_out_narrow(rows)
            return
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        for text, field in rows:
            form.addRow(text, field)

    def _lay_out_narrow(self, rows: list[tuple[str, QWidget | QHBoxLayout]]) -> None:
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        places = ((0, 0, 2), (1, 0, 2), (2, 0, 1), (2, 1, 1), (3, 0, 2), (4, 0, 2), (5, 0, 2))
        for (text, field), (row, column, across) in zip(rows, places, strict=True):
            label = QLabel(text)
            label.setObjectName("hint")
            grid.addWidget(label, 2 * row, column, 1, across)
            if isinstance(field, QHBoxLayout):
                grid.addLayout(field, 2 * row + 1, column, 1, across)
                continue
            label.setBuddy(field)
            field.setAccessibleName(text)
            grid.addWidget(field, 2 * row + 1, column, 1, across)

    @staticmethod
    def _combo(defaults: list[str], used: list[str]) -> QComboBox:
        combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        # a long office name must not push the whole form wider
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(10)
        items = [_tr(d) for d in defaults]
        items += [u for u in used if u not in items]
        combo.addItem("")
        combo.addItems(items)
        combo.setCurrentIndex(0)
        return combo

    def metadata(self) -> RecordMetadata:
        """Values as entered (validated later by the service)."""
        doc_date = self.date.date().toString("yyyy-MM-dd") if self.date_known.isChecked() else None
        return RecordMetadata(ref_no=self.ref_no.text(), title=self.title.text(),
                              doc_type=self.doc_type.currentText(),
                              office=self.office.currentText(), doc_date=doc_date,
                              tags=split_tags(self.tags.text()),
                              language=self.language.currentData() or "eng+fil")

    def set_record(self, record: Record) -> None:
        """Show a record's values."""
        self.ref_no.setText(record.ref_no)
        self.title.setText(record.title)
        self.doc_type.setCurrentText(record.doc_type)
        self.office.setCurrentText(record.office)
        if record.doc_date:
            day = dt.date.fromisoformat(record.doc_date)
            self.date.setDate(QDate(day.year, day.month, day.day))
        self.date_known.setChecked(bool(record.doc_date))
        self.tags.setText(", ".join(record.tags))
        fill_language_combo(self.language, record.language)
        self._shown = self.metadata()

    def changed(self) -> bool:
        """True when something was typed since the record was shown."""
        return self._shown is not None and self.metadata() != self._shown

    def reset(self, keep: bool = True) -> None:
        """Clear the per-record fields; with ``keep`` the type, office and language stay."""
        self.ref_no.clear()
        self.title.clear()
        self.tags.clear()
        if not keep:
            self.doc_type.setCurrentIndex(0)
            self.office.setCurrentIndex(0)
            self.date_known.setChecked(False)
            fill_language_combo(self.language)

    def set_read_only(self, read_only: bool) -> None:
        """Lock or unlock every field."""
        for widget in (self.ref_no, self.title, self.tags):
            widget.setReadOnly(read_only)
        for widget in (self.doc_type, self.office, self.language, self.date_known):
            widget.setEnabled(not read_only)
        self.date.setEnabled(not read_only and self.date_known.isChecked())
