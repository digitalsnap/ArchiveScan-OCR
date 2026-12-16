"""Application look: "Silip", a light table with a loupe, in daylight.

The window is a pale room. Scans lie on lit panels, the way slides lie on a light table, and
a round loupe shows what is under it at reading size. The loupe never covers a status or a
message; status always appears in words, with a small dot or square beside it.

Colour jobs:

- magenta (``GLASS``): what is under the loupe now, and the one action on it
- plum (``PLUM``): the main action of a screen that is not about the loupe
- amber: words still to check
- status colours: always next to the status in words

Everything is drawn with Windows' own fonts and Qt's painter; no look depends on a download.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from app import config

ROOM = "#F0EDF5"            # behind everything
RAIL = "#E7E2EF"            # the screen list at the left
RAIL_LINE = "#D6CFE1"
PAPER = "#FFFFFF"
LIT_MID = "#F2F8FA"         # the light table: white in the middle, cooler at the edge
LIT_EDGE = "#DCE9EF"
LIT_LINE = "#C2D2DA"
INK = "#231A2D"             # text (13:1 or better on every surface)
MUTED = "#5D5269"           # hints, headings of tables (5.7:1 or better)
RULE = "#D9DEE8"            # row rules and panel edges
CONTROL_EDGE = "#83789A"    # button, field and tick-box outlines (3.2:1 or better)
CONTROL_EDGE_HOVER = "#62577A"
HOVER = "#F7F4FB"
PRESSED = "#E6E0F0"
PLUM = "#4B3B5C"            # the main action of a screen
PLUM_HOVER = "#5D4B71"
PLUM_PRESSED = "#392C47"
GLASS = "#C40D58"           # what is under the loupe, and its action
GLASS_HOVER = "#A90B4B"
GLASS_PRESSED = "#8C083D"
GLASS_PALE = "#FCE3EE"
DISABLED_INK = "#8F879A"
DISABLED_EDGE = "#D4CEDF"
DISABLED_FILL = "#F3F1F7"
WEAK_BG = "#FFE39A"         # words the reader was unsure of
AI_MARK_BG = "#DDCFF4"      # words automatic correction changed (ink on it: 10:1)
AI_MARK_LINE = "#6A4FA3"    # their dotted underline, the mark that does not rely on colour
HIGHLIGHT = GLASS           # the word being checked on the scan
BAR_BLUE = "#3F7C9E"        # bars in the checking report: one blue, the length is compared
MOUNT = "#CFC7DC"           # the card frame of an approved record's slide
OK_INK = "#17613A"
WARN_FILL, WARN_EDGE, WARN_INK = "#FFF1CC", "#E0B64A", "#5E3F00"
NOTE_FILL, NOTE_EDGE, NOTE_INK = "#FCE6E1", "#E0A193", "#7A1F12"
PANEL_RADIUS = 14           # px, lit and paper panels

STYLESHEET = f"""
QMainWindow, QDialog {{ background: {ROOM}; }}
QMessageBox {{ background: {PAPER}; }}

QMenuBar {{ background: {ROOM}; border-bottom: 1px solid {RAIL_LINE}; padding: 2px 4px; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; border-radius: 6px; }}
QMenuBar::item:selected {{ background: {PRESSED}; }}
QMenu {{ background: {PAPER}; border: 1px solid {CONTROL_EDGE}; padding: 5px; }}
QMenu::item {{ padding: 7px 28px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {GLASS_PALE}; color: {INK}; }}
QMenu::item:disabled {{ color: {DISABLED_INK}; }}
QMenu::separator {{ height: 1px; background: {RULE}; margin: 4px 8px; }}

QFrame#rail {{ background: {RAIL}; border: none; border-right: 1px solid {RAIL_LINE}; }}
QListWidget#nav {{ background: transparent; border: none; outline: 0; }}

QFrame#card {{
    background: {PAPER}; border: 1px solid {RULE}; border-radius: {PANEL_RADIUS}px;
}}
QFrame#segments {{
    background: {RAIL}; border: 1px solid {RAIL_LINE}; border-radius: 18px;
}}
QPushButton#segment {{
    background: transparent; border: 1px solid transparent; border-radius: 15px;
    padding: 4px 16px; min-height: 20px; color: {INK}; font-weight: 600;
}}
QPushButton#segment:hover {{ background: {HOVER}; }}
QPushButton#segment:checked {{ background: {PAPER}; border-color: {CONTROL_EDGE}; }}
QPushButton#segment:focus {{ border: 2px solid {GLASS}; padding: 3px 15px; }}

QLabel#pageTitle {{ font-size: 18pt; font-weight: 600; color: {INK}; }}
QLabel#sectionTitle {{ font-size: 11.5pt; font-weight: 600; color: {INK}; }}
QLabel#glassTitle {{ font-size: 13pt; font-weight: 600; color: {INK}; }}
QLabel#bigWord {{ font-size: 18pt; font-weight: 600; color: {INK}; }}
QLabel#bigFigure {{ font-size: 46pt; font-weight: 600; color: {INK}; }}
QLabel#figure {{ font-size: 11pt; font-weight: 600; color: {INK}; }}
QLabel#toCheck {{ font-weight: 600; color: #7F4E00; }}
QLabel#hint {{ color: {MUTED}; }}
QLabel#good {{ color: {OK_INK}; font-weight: 600; }}
QLabel#warning {{
    background: {WARN_FILL}; border: 1px solid {WARN_EDGE}; border-radius: 8px;
    padding: 7px 12px; color: {WARN_INK};
}}
QLabel#note {{
    background: {NOTE_FILL}; border: 1px solid {NOTE_EDGE}; border-radius: 8px;
    padding: 7px 12px; color: {NOTE_INK};
}}
QLabel#badge {{ font-size: 11pt; font-weight: 600; padding: 2px 0 2px 18px; }}

QPushButton {{
    background: {PAPER}; color: {INK}; border: 1px solid {CONTROL_EDGE}; border-radius: 17px;
    padding: 6px 16px; min-height: 20px;
}}
QPushButton:hover {{ background: {HOVER}; border-color: {CONTROL_EDGE_HOVER}; }}
QPushButton:pressed {{ background: {PRESSED}; }}
QPushButton:focus {{ border: 2px solid {GLASS}; padding: 5px 15px; }}
QPushButton:disabled {{
    color: {DISABLED_INK}; border-color: {DISABLED_EDGE}; background: {DISABLED_FILL};
}}
QPushButton:checked {{ background: {GLASS_PALE}; border-color: {GLASS}; }}
QPushButton#primary, QPushButton#glass {{
    color: white; font-weight: 600; padding: 6px 20px;
}}
QPushButton#primary {{ background: {PLUM}; border: 1px solid {PLUM}; }}
QPushButton#primary:hover {{ background: {PLUM_HOVER}; border-color: {PLUM_HOVER}; }}
QPushButton#primary:pressed {{ background: {PLUM_PRESSED}; }}
QPushButton#primary:focus {{ border: 2px solid {GLASS}; padding: 5px 19px; }}
QPushButton#glass {{ background: {GLASS}; border: 1px solid {GLASS}; }}
QPushButton#glass:hover {{ background: {GLASS_HOVER}; border-color: {GLASS_HOVER}; }}
QPushButton#glass:pressed {{ background: {GLASS_PRESSED}; }}
QPushButton#glass:focus {{ border: 2px solid {INK}; padding: 5px 19px; }}
QPushButton#primary:disabled, QPushButton#glass:disabled {{
    background: #DAD4E3; border-color: #DAD4E3; color: #6F6680;
}}
QPushButton#danger {{ color: #A3271B; }}
QPushButton#danger:disabled {{ color: #C3A09C; }}
QPushButton#round {{ padding: 6px 0; min-width: 34px; max-width: 34px; }}
QPushButton#round:focus {{ padding: 5px 0; }}
QPushButton#section {{
    background: transparent; border: 1px solid transparent; border-radius: 10px;
    text-align: left; padding: 9px 14px; font-weight: 600;
}}
QPushButton#section:hover {{ background: {HOVER}; }}
QPushButton#section:checked {{ background: {PAPER}; border-color: {CONTROL_EDGE}; }}
QPushButton#section:focus {{ border: 2px solid {GLASS}; padding: 8px 13px; }}

QLineEdit, QComboBox, QSpinBox, QDateEdit, QPlainTextEdit {{
    background: {PAPER}; color: {INK}; border: 1px solid {CONTROL_EDGE}; border-radius: 8px;
    padding: 5px 8px; selection-background-color: {PLUM}; selection-color: white;
    placeholder-text-color: {MUTED};
}}
QLineEdit, QComboBox, QSpinBox, QDateEdit {{ min-height: 20px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus {{
    border: 2px solid {GLASS}; padding: 4px 7px;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateEdit:disabled,
QPlainTextEdit:disabled {{
    background: {DISABLED_FILL}; color: #746B81; border-color: {DISABLED_EDGE};
}}
QLineEdit:read-only, QPlainTextEdit:read-only {{ background: {DISABLED_FILL}; }}
QLineEdit#searchBox {{
    border-radius: 20px; min-height: 24px; padding: 8px 16px; font-size: 12.5pt;
}}
QLineEdit#searchBox:focus {{ padding: 7px 15px; }}
QComboBox QAbstractItemView {{
    background: {PAPER}; border: 1px solid {CONTROL_EDGE}; outline: 0; padding: 4px;
    selection-background-color: {GLASS_PALE}; selection-color: {INK};
}}
QComboBox QAbstractItemView::item {{ min-height: 26px; }}

QGroupBox {{
    font-weight: 600; color: {INK}; border: 1px solid {RULE}; border-radius: 10px;
    margin-top: 14px; padding: 12px 10px 10px 10px; background: {PAPER};
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 5px; }}
QGroupBox:flat {{
    border: none; border-top: 1px solid {RULE}; border-radius: 0; padding: 0;
    background: transparent;
}}

QCheckBox, QRadioButton, QGroupBox {{ spacing: 9px; }}
QCheckBox, QRadioButton {{ padding: 3px 4px; border: 1px solid transparent; border-radius: 6px; }}
QCheckBox:focus, QRadioButton:focus {{ border-color: {GLASS}; }}
QCheckBox::indicator, QGroupBox::indicator {{
    width: 16px; height: 16px; border: 1px solid {CONTROL_EDGE}; border-radius: 4px;
    background: {PAPER};
}}
QRadioButton::indicator {{
    width: 16px; height: 16px; border: 1px solid {CONTROL_EDGE}; border-radius: 9px;
    background: {PAPER};
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QGroupBox::indicator:hover {{
    border-color: {CONTROL_EDGE_HOVER};
}}
QCheckBox::indicator:checked, QGroupBox::indicator:checked {{
    background: {PLUM}; border-color: {PLUM};
}}
QRadioButton::indicator:checked {{ border-color: {PLUM}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: #746B81; }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled,
QGroupBox::indicator:disabled {{ border-color: {DISABLED_EDGE}; background: {DISABLED_FILL}; }}

QTableView, QListWidget {{
    background: {PAPER}; border: 1px solid {RULE}; border-radius: 8px;
    gridline-color: {RULE}; outline: 0;
    selection-background-color: {GLASS_PALE}; selection-color: {INK};
}}
QTableView[frameless="true"] {{ border: none; background: transparent; }}
QTableView::item {{ padding: 0 8px; border-bottom: 1px solid {RULE}; }}
QTableView::item:selected, QTableView::item:selected:!active {{ background: {PAPER}; }}
QTableView[frameless="false"]::item:selected {{ background: {GLASS_PALE}; }}
QListWidget::item {{ padding: 7px 8px; border-bottom: 1px solid {RULE}; }}
QListWidget::item:selected {{ background: {GLASS_PALE}; color: {INK}; }}
QListView#slides, QGraphicsView#scan {{ background: transparent; border: none; outline: 0; }}
QGraphicsView#scan {{ border: 1px solid transparent; border-radius: 6px; }}
QGraphicsView#scan:focus, QListWidget:focus {{ border: 1px solid {GLASS}; }}
QListWidget#nav:focus {{ border: none; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: transparent; color: {MUTED}; font-weight: 600; border: none;
    border-bottom: 2px solid #9DB1BC; padding: 7px 8px;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabWidget::tab-bar {{ left: 0; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent; color: {INK}; border: 1px solid transparent; border-radius: 12px;
    padding: 5px 16px; margin: 0 4px 6px 0; font-weight: 600;
}}
QTabBar::tab:hover:!selected {{ background: {PRESSED}; }}
QTabBar::tab:selected {{ background: {PAPER}; border-color: {CONTROL_EDGE}; }}
QTabBar::tab:focus {{ border-color: {GLASS}; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget#scrolled {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 13px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 13px; margin: 0; }}
QScrollBar::handle:vertical {{
    background: #978CAD; border-radius: 4px; min-height: 32px; margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #978CAD; border-radius: 4px; min-width: 32px; margin: 2px;
}}
QScrollBar::handle:hover {{ background: {CONTROL_EDGE}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QAbstractScrollArea::corner {{ background: transparent; border: none; }}

QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {RAIL_LINE}; }}

QStatusBar {{ background: {ROOM}; border-top: 1px solid {RAIL_LINE}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {MUTED}; padding: 2px 10px; }}
QStatusBar QPushButton {{
    background: transparent; border: none; color: {MUTED}; padding: 2px 10px; min-height: 0;
    text-decoration: underline; border-radius: 6px;
}}
QStatusBar QPushButton:hover {{ background: {PRESSED}; color: {INK}; }}
QStatusBar QPushButton:focus {{ border: 1px solid {GLASS}; padding: 1px 9px; }}
QStatusBar QPushButton#licenceWarning {{
    background: {WARN_FILL}; border: 1px solid {WARN_EDGE}; color: {WARN_INK};
    padding: 1px 9px;
}}
QFrame#licenceBanner {{
    background: {WARN_FILL}; border: 1px solid {WARN_EDGE}; border-radius: 10px;
}}
QFrame#licenceBanner QLabel {{ color: {WARN_INK}; }}

QToolTip {{ background: {INK}; color: white; border: none; padding: 5px 9px; }}

QProgressBar {{
    background: {RAIL}; border: 1px solid {RAIL_LINE}; border-radius: 4px;
    min-height: 8px; max-height: 8px;
}}
QProgressBar::chunk {{ background: {GLASS}; border-radius: 3px; }}

QTextEdit#documentEditor {{
    background: {PAPER}; font-size: 11.5pt; border: 1px solid {RULE};
    border-radius: {PANEL_RADIUS}px; padding: 4px;
    selection-background-color: {GLASS}; selection-color: white;
}}
QTextEdit#documentEditor:focus {{ border-color: {CONTROL_EDGE}; }}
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
    subcontrol-origin: padding; subcontrol-position: center right; width: 26px; border: none;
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
    border: none; border-left: 1px solid {RULE}; border-top-right-radius: 8px;
}}
QSpinBox::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 22px;
    border: none; border-left: 1px solid {RULE}; border-top: 1px solid {RULE};
    border-bottom-right-radius: 8px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {HOVER}; }}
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


def semibold(base: QFont | None = None, scale: float = 1.0) -> QFont:
    """``base`` (the application font by default) in semibold, ``scale`` times its size."""
    font = QFont(base) if base is not None else QFont()
    font.setWeight(QFont.Weight.DemiBold)
    if scale != 1.0:
        font.setPointSizeF(font.pointSizeF() * scale)
    return font


def restyle(widget: QWidget, name: str) -> None:
    """Give a widget another style name and apply it (only when it changed)."""
    if widget.objectName() == name:
        return
    widget.setObjectName(name)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def apply_theme(app: QApplication) -> None:
    """Fusion style, light palette, slightly larger base font for readability."""
    app.setStyle("Fusion")
    palette = QPalette()
    for role, colour in (
            (QPalette.ColorRole.Window, ROOM), (QPalette.ColorRole.WindowText, INK),
            (QPalette.ColorRole.Base, PAPER), (QPalette.ColorRole.AlternateBase, HOVER),
            (QPalette.ColorRole.Text, INK), (QPalette.ColorRole.Button, PAPER),
            (QPalette.ColorRole.ButtonText, INK), (QPalette.ColorRole.Highlight, PLUM),
            (QPalette.ColorRole.HighlightedText, PAPER), (QPalette.ColorRole.Link, PLUM),
            (QPalette.ColorRole.ToolTipBase, INK), (QPalette.ColorRole.ToolTipText, PAPER),
            (QPalette.ColorRole.PlaceholderText, MUTED)):
        palette.setColor(role, QColor(colour))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText,
                 QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#746B81"))
    app.setPalette(palette)
    font = QFont(app.font())
    font.setPointSizeF(max(font.pointSizeF(), 10.0))
    app.setFont(font)
    app.setStyleSheet(STYLESHEET + arrow_rules(config.resources_dir() / "icons"))
