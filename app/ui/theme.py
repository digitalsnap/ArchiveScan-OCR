"""One consistent light look on every office PC (Fusion style + fixed palette).

The look is a records room kept in order: a manila folder rail, white bond paper for the
work, coloured file tabs for record status and typed label strips for reference numbers.
Colours have fixed jobs and are not reused for decoration:

* ``ACCENT`` (ink navy) only on things you can press as the main action of a screen.
* ``CURRENT`` (blue) only for "where you are now": the selected row, keyboard focus and the
  word being checked on the scan.
* Status colours (``app.ui.messages``) only in status tabs, badges and status text, always
  next to the status in words.
* ``WEAK_BG`` (yellow) only on words the reader was unsure of, and ``AI_MARK_BG`` (lavender,
  always with a dotted ``AI_MARK_LINE`` underline) only on words automatic correction changed.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from app import config

MANILA = "#E3CF95"          # the folder rail and file tabs
MANILA_HOVER = "#EADBAE"
MANILA_EDGE = "#B99A55"     # folder edges and tab outlines
RAIL_EDGE = 4               # px, the folder edge down the rail's right side
MANILA_PALE = "#F4EEDC"     # menu bar and status bar
MANILA_RULE = "#D8C89A"
KRAFT = "#3A2E1C"           # headings, table head rule
INK = "#2B2418"             # body text
MUTED = "#6B6253"           # hints and table headings (6:1 on white)
RAIL_MUTED = "#5A4A2A"      # secondary text on manila (5:1)
PAPER = "#FFFFFF"
RULE = "#E6E0D2"            # row rules and panel edges
CONTROL_EDGE = "#968D79"    # button, field and tick-box outlines (3.3:1 on white)
CONTROL_EDGE_HOVER = "#7E7562"
LABEL_EDGE = "#CFC6B2"      # the typed label strip around a reference number
ACCENT = "#1E3A5F"          # ink navy: the main action of a screen
ACCENT_HOVER = "#2A4D7A"
ACCENT_PRESSED = "#152B47"
CURRENT = "#2563C9"         # where you are now
CURRENT_FILL = "#EAF1FB"
REVIEW_AMBER = "#D9A021"    # the "needs review" count on the rail
DESK = "#E4E0D7"            # behind the scan: warm, but neutral enough to judge the paper
WEAK_BG = "#FBE7A8"         # words the reader was unsure of
AI_MARK_BG = "#DDCFF4"      # words automatic correction changed (ink on it: 10:1)
AI_MARK_LINE = "#6A4FA3"    # their dotted underline, the mark that does not rely on colour
HIGHLIGHT = CURRENT         # the word being checked on the scan

STYLESHEET = f"""
QMainWindow, QDialog {{ background: {PAPER}; }}

QMenuBar {{
    background: {MANILA_PALE}; border-bottom: 1px solid {MANILA_RULE}; padding: 2px 4px;
}}
QMenuBar::item {{ padding: 4px 10px; background: transparent; border-radius: 3px; }}
QMenuBar::item:selected {{ background: {MANILA}; }}
QMenu {{ background: {PAPER}; border: 1px solid {CONTROL_EDGE}; padding: 4px; }}
QMenu::item {{ padding: 6px 28px 6px 12px; border-radius: 3px; }}
QMenu::item:selected {{ background: {CURRENT_FILL}; color: {INK}; }}
QMenu::separator {{ height: 1px; background: {RULE}; margin: 4px 8px; }}

QFrame#rail {{ background: {MANILA}; border: none; }}
QLabel#brand {{
    color: {KRAFT}; font-size: 12pt; font-weight: 700; padding: 18px 16px 16px 20px;
}}
QListWidget#nav {{
    background: {MANILA}; color: {KRAFT}; border: none; font-size: 10.5pt; outline: 0;
}}
QListWidget#nav::item {{
    padding: 9px 12px; margin: 1px 0 1px 10px;
    border: 1px solid transparent; border-right: none;
    border-top-left-radius: 6px; border-bottom-left-radius: 6px;
}}
QListWidget#nav::item:hover {{ background: {MANILA_HOVER}; color: {KRAFT}; }}
QListWidget#nav::item:selected {{
    background: {PAPER}; color: {INK}; border-color: {MANILA_EDGE};
}}
QListWidget#nav::item:disabled {{ color: {RAIL_MUTED}; }}

QLabel#pageTitle {{ font-size: 17pt; font-weight: 600; color: {KRAFT}; }}
QLabel#hint {{ color: {MUTED}; }}
QLabel#warning {{
    background: #FCF3DC; border: 1px solid #E2C26E; border-radius: 3px; padding: 6px 10px;
    color: #5E3F00;
}}
QLabel#note {{
    background: #FBEAE6; border: 1px solid #E3A89C; border-radius: 3px; padding: 6px 10px;
    color: #7A2414;
}}
QLabel#badge {{ font-size: 11pt; font-weight: 600; padding: 2px 0 2px 18px; }}

QPushButton {{
    background: {PAPER}; color: {INK}; border: 1px solid {CONTROL_EDGE}; border-radius: 3px;
    padding: 6px 14px; min-height: 18px;
}}
QPushButton:hover {{ background: #F7F3E8; border-color: {CONTROL_EDGE_HOVER}; }}
QPushButton:pressed {{ background: #EFE8D6; }}
QPushButton:focus {{ border: 2px solid {CURRENT}; padding: 5px 13px; }}
QPushButton:disabled {{ color: #A39B8B; border-color: #DDD6C6; background: #FBFAF6; }}
QPushButton#primary {{
    background: {ACCENT}; color: white; border: 1px solid {ACCENT}; font-weight: 600;
    padding: 6px 18px;
}}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#primary:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#primary:focus {{ border: 2px solid #8FB0E6; padding: 5px 17px; }}
QPushButton#primary:disabled {{ background: #B9C3D0; border-color: #B9C3D0; color: #F5F7FA; }}
QPushButton#danger {{ color: #A8321F; }}
QPushButton#danger:disabled {{ color: #D3A79E; }}

QLineEdit, QComboBox, QSpinBox, QDateEdit, QPlainTextEdit {{
    background: {PAPER}; color: {INK}; border: 1px solid {CONTROL_EDGE}; border-radius: 3px;
    padding: 4px 6px; selection-background-color: {CURRENT}; selection-color: white;
    placeholder-text-color: #6B6253;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus {{
    border-color: {CURRENT};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateEdit:disabled,
QPlainTextEdit:disabled {{ background: #F7F5EF; color: #8A8273; }}
QLineEdit:read-only, QPlainTextEdit:read-only {{ background: #FBFAF6; }}
QComboBox QAbstractItemView {{
    background: {PAPER}; border: 1px solid {CONTROL_EDGE}; outline: 0;
    selection-background-color: {CURRENT_FILL}; selection-color: {INK};
}}

QGroupBox {{
    font-weight: 600; color: {KRAFT}; border: 1px solid {RULE}; border-radius: 4px;
    margin-top: 14px; padding: 10px 8px 8px 8px;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
QGroupBox:flat {{ border: none; border-top: 1px solid {RULE}; border-radius: 0; padding: 0; }}

QCheckBox, QRadioButton, QGroupBox {{ spacing: 7px; }}
QCheckBox::indicator, QGroupBox::indicator {{
    width: 14px; height: 14px; border: 1px solid {CONTROL_EDGE}; border-radius: 2px;
    background: {PAPER};
}}
QRadioButton::indicator {{
    width: 14px; height: 14px; border: 1px solid {CONTROL_EDGE}; border-radius: 8px;
    background: {PAPER};
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QGroupBox::indicator:hover {{
    border-color: {CONTROL_EDGE_HOVER};
}}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{ border-color: {CURRENT}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: #8A8273; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled,
QGroupBox::indicator:disabled {{ border-color: #DDD6C6; background: #F7F5EF; }}

QTableView {{
    background: {PAPER}; border: 1px solid {RULE}; gridline-color: {RULE}; outline: 0;
    selection-background-color: {CURRENT_FILL}; selection-color: {INK};
}}
QTableView[frameless="true"] {{ border: none; }}
QTableView::item {{ padding: 0 8px; border-bottom: 1px solid {RULE}; }}
QTableView::item:selected, QTableView::item:selected:!active {{
    background: {CURRENT_FILL};
}}
QHeaderView {{ background: {PAPER}; }}
QHeaderView::section {{
    background: {PAPER}; color: {MUTED}; font-weight: 600; border: none;
    border-bottom: 2px solid {KRAFT}; padding: 7px 8px;
}}
QTableCornerButton::section {{ background: {PAPER}; border: none; }}

QTabWidget::pane {{ border: 1px solid {MANILA_EDGE}; top: -1px; background: {PAPER}; }}
QTabBar::tab {{
    background: {MANILA}; color: {KRAFT}; border: 1px solid {MANILA_EDGE};
    border-bottom: none; border-top-left-radius: 6px; border-top-right-radius: 6px;
    padding: 7px 18px; margin-right: 3px;
}}
QTabBar::tab:!selected {{ margin-top: 3px; }}
QTabBar::tab:hover:!selected {{ background: {MANILA_HOVER}; }}
QTabBar::tab:selected {{ background: {PAPER}; color: {INK}; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
QScrollBar::handle:vertical {{
    background: #D6CBB0; border-radius: 4px; min-height: 28px; margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #D6CBB0; border-radius: 4px; min-width: 28px; margin: 2px;
}}
QScrollBar::handle:hover {{ background: {MANILA_EDGE}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QAbstractScrollArea::corner {{ background: transparent; border: none; }}

QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {RULE}; }}

QStatusBar {{ background: {MANILA_PALE}; border-top: 1px solid {MANILA_RULE}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: #4E4229; padding: 2px 10px; }}
QStatusBar QPushButton#licenceStatus {{
    background: transparent; border: none; color: #4E4229; padding: 2px 10px; min-height: 0;
    text-decoration: underline;
}}
QStatusBar QPushButton#licenceWarning {{
    background: #FCF3DC; border: 1px solid #E2C26E; border-radius: 3px; color: #5E3F00;
    padding: 1px 9px; min-height: 0; text-decoration: underline;
}}
QFrame#licenceBanner {{
    background: #FCF3DC; border: 1px solid #E2C26E; border-radius: 3px;
}}
QFrame#licenceBanner QLabel {{ color: #5E3F00; }}

QToolTip {{ background: {INK}; color: white; border: none; padding: 4px 8px; }}

QProgressBar {{
    background: {MANILA_PALE}; border: 1px solid {MANILA_RULE}; border-radius: 4px;
    min-height: 8px; max-height: 8px;
}}
QProgressBar::chunk {{ background: {KRAFT}; border-radius: 3px; }}

QTextEdit#documentEditor {{
    background: {PAPER}; font-size: 11.5pt; border: 1px solid {RULE};
    selection-background-color: {CURRENT}; selection-color: white;
}}
"""


# Images in resources/icons that arrow_rules() uses (drawn by tools/ui_icons.py).
UI_IMAGES = ("chevron-down", "chevron-down-disabled", "chevron-up", "chevron-up-disabled",
             "check", "check-disabled", "dot", "dot-disabled")


def arrow_rules(icons: Path) -> str:
    """Arrows, ticks and radio dots. Qt stops drawing its own once these parts are restyled,
    so the images come from resources/icons (drawn by tools/ui_icons.py)."""
    def url(name: str) -> str:
        return f'url("{(icons / f"{name}.png").as_posix()}")'

    return f"""
QComboBox, QDateEdit {{ padding-right: 26px; }}
QComboBox::drop-down, QDateEdit::drop-down {{
    subcontrol-origin: padding; subcontrol-position: center right; width: 24px; border: none;
}}
QComboBox::down-arrow, QDateEdit::down-arrow {{
    image: {url("chevron-down")}; width: 10px; height: 6px;
}}
QComboBox::down-arrow:disabled, QDateEdit::down-arrow:disabled {{
    image: {url("chevron-down-disabled")};
}}
QCheckBox::indicator:checked, QGroupBox::indicator:checked {{ image: {url("check")}; }}
QCheckBox::indicator:checked:disabled, QGroupBox::indicator:checked:disabled {{
    image: {url("check-disabled")};
}}
QRadioButton::indicator:checked {{ image: {url("dot")}; }}
QRadioButton::indicator:checked:disabled {{ image: {url("dot-disabled")}; }}
QSpinBox {{ padding-right: 24px; }}
QSpinBox::up-button {{
    subcontrol-origin: border; subcontrol-position: top right; width: 22px;
    border: none; border-left: 1px solid {RULE}; border-top-right-radius: 3px;
}}
QSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 22px;
    border: none; border-left: 1px solid {RULE}; border-top: 1px solid {RULE};
    border-bottom-right-radius: 3px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: #F7F3E8; }}
QSpinBox::up-arrow {{ image: {url("chevron-up")}; width: 10px; height: 6px; }}
QSpinBox::down-arrow {{ image: {url("chevron-down")}; width: 10px; height: 6px; }}
QSpinBox::up-arrow:disabled, QSpinBox::up-arrow:off {{ image: {url("chevron-up-disabled")}; }}
QSpinBox::down-arrow:disabled, QSpinBox::down-arrow:off {{
    image: {url("chevron-down-disabled")};
}}
"""


def tabular_figures(widget: QWidget) -> None:
    """Digits of equal width, so columns of dates, pages and counts line up."""
    font = QFont(widget.font())
    font.setFeature(QFont.Tag("tnum"), 1)
    widget.setFont(font)


def apply_theme(app: QApplication) -> None:
    """Fusion style, light palette, slightly larger base font for readability."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(PAPER))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(INK))
    palette.setColor(QPalette.ColorRole.Base, QColor(PAPER))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#FAF7EF"))
    palette.setColor(QPalette.ColorRole.Text, QColor(INK))
    palette.setColor(QPalette.ColorRole.Button, QColor(PAPER))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(INK))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(CURRENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.Link, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(INK))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#77705F"))
    app.setPalette(palette)
    font = QFont(app.font())
    font.setPointSizeF(max(font.pointSizeF(), 10.0))
    app.setFont(font)
    app.setStyleSheet(STYLESHEET + arrow_rules(config.resources_dir() / "icons"))
