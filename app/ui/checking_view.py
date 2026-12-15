"""The checking report: how long checking takes per page, and how much the reading needed
fixing, on the office's own records. Shown as a tab of the administrator's screen.

Useful in the 30-day trial: it answers, with the office's own papers, how many minutes of
staff time a page takes and how many words a person still has to correct.
"""

from __future__ import annotations

from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.services.checking_service import CheckingReport, Totals
from app.services.errors import ServiceError
from app.ui.common import UiContext, hint, ruled_table, run_with_wait
from app.ui.messages import show_error

PERIODS = (30, None)  # days; None: every approved record
NONE = "—"


def number(value: float | None, digits: int = 1) -> str:
    """A figure for the report ("—" when there is nothing to show)."""
    return NONE if value is None else f"{value:,.{digits}f}"


class CheckingTab(QWidget):
    """Minutes of checking per page and words corrected, from approved records."""

    def __init__(self, ctx: UiContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.report: CheckingReport | None = None
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.period = QComboBox()
        self.period.addItem(self.tr("Approved in the last 30 days"), PERIODS[0])
        self.period.addItem(self.tr("All approved records"), PERIODS[1])
        self.period.currentIndexChanged.connect(self.refresh)
        refresh = QPushButton(self.tr("Refresh"))
        refresh.clicked.connect(self.refresh)
        self.copy_button = QPushButton(self.tr("Copy figures"))
        self.copy_button.setToolTip(self.tr("Put the figures on the clipboard, to paste into a "
                                            "spreadsheet or a letter"))
        self.copy_button.clicked.connect(self.copy)
        bar.addWidget(QLabel(self.tr("Records:")))
        bar.addWidget(self.period)
        bar.addWidget(refresh)
        bar.addWidget(self.copy_button)
        bar.addStretch(1)
        layout.addLayout(bar)

        self.form = QFormLayout()
        self.form.setHorizontalSpacing(24)
        self.values: dict[str, QLabel] = {}
        for key, title in self._summary_titles():
            label = QLabel(NONE)
            if key == "minutes":
                font = QFont(label.font())
                font.setBold(True)
                label.setFont(font)
            self.values[key] = label
            self.form.addRow(title, label)
        layout.addLayout(self.form)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(self._table_headers())
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        ruled_table(self.table, framed=False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)
        layout.addWidget(hint(self.tr(
            "Checking time is counted in Review while someone uses the keyboard or mouse on a "
            "record they can change or approve; pauses over 2 minutes are left out. Times are "
            "added up per record, never per person. Only approved records are counted, and "
            "blank pages are left out. Corrected words compare the text as read with the "
            "approved text.")))

    def _summary_titles(self) -> list[tuple[str, str]]:
        return [("records", self.tr("Records approved")),
                ("pages", self.tr("Pages checked")),
                ("time", self.tr("Checking time")),
                ("minutes", self.tr("Minutes per page")),
                ("median", self.tr("Minutes per page, middle record")),
                ("per_hour", self.tr("Pages per hour of checking")),
                ("auto", self.tr("Words changed by automatic correction, per 100 read")),
                ("people", self.tr("Words corrected by people, per 100 read")),
                ("in_progress", self.tr("Records still being checked"))]

    def _table_headers(self) -> list[str]:
        return [self.tr("Kind of document"), self.tr("Records"), self.tr("Pages"),
                self.tr("Minutes per page"), self.tr("Corrected by people, per 100 words")]

    def duration(self, seconds: float) -> str:
        """Hours and minutes."""
        minutes = round(seconds / 60.0)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return self.tr("{hours} h {minutes} min").format(hours=hours, minutes=minutes)
        return self.tr("{minutes} min").format(minutes=minutes)

    def _type_name(self, doc_type: str) -> str:
        return doc_type or self.tr("(kind not given)")

    def refresh(self) -> None:
        """Work out the report again."""
        checking, user, days = self.ctx.services.checking, self.ctx.user, self.period.currentData()
        try:  # compares each record's text as read with the approved text: can take a while
            self.report = run_with_wait(self, self.tr("Checking time"),
                                        self.tr("Adding up the checking time…"),
                                        lambda: checking.report(user, days=days))
        except ServiceError as exc:
            show_error(self, exc)
            return
        self._show(self.report)

    def _summary_values(self, report: CheckingReport) -> dict[str, str]:
        total: Totals = report.total
        return {"records": f"{total.records:,}", "pages": f"{total.pages:,}",
                "time": self.duration(total.seconds),
                "minutes": number(total.minutes_per_page),
                "median": number(report.median_minutes_per_page),
                "per_hour": number(total.pages_per_hour, 0),
                "auto": number(total.auto_per_100),
                "people": number(total.people_per_100),
                "in_progress": f"{report.in_progress:,}"}

    def _rows(self, report: CheckingReport) -> list[list[str]]:
        return [[self._type_name(name), f"{t.records:,}", f"{t.pages:,}",
                 number(t.minutes_per_page), number(t.people_per_100)]
                for name, t in report.by_type]

    def _show(self, report: CheckingReport) -> None:
        for key, value in self._summary_values(report).items():
            self.values[key].setText(value)
        rows = self._rows(report)
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(value))
        self.copy_button.setEnabled(report.total.records > 0)

    def figures_text(self) -> str:
        """The report as tab-separated lines (title, value; then the table)."""
        if self.report is None:
            return ""
        values = self._summary_values(self.report)
        lines = [self.period.currentText()]
        lines += [f"{title}\t{values[key]}" for key, title in self._summary_titles()]
        lines += ["", "\t".join(self._table_headers())]
        lines += ["\t".join(row) for row in self._rows(self.report)]
        return "\n".join(lines)

    def copy(self) -> None:
        """Put the figures on the clipboard (no record text, only counts and times)."""
        QGuiApplication.clipboard().setText(self.figures_text())
