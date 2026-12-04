"""One consistent light look on every office PC (Fusion style + fixed palette)."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#1d4f91"
WEAK_BG = "#fff2a8"
HIGHLIGHT = "#e03131"

STYLESHEET = f"""
QMainWindow, QDialog {{ background: #f5f6f8; }}
QListWidget#nav {{
    background: #1f2a37; color: #e5e9f0; border: none; font-size: 10.5pt;
    padding-top: 8px; outline: 0;
}}
QListWidget#nav::item {{ padding: 10px 14px; border-left: 3px solid transparent; }}
QListWidget#nav::item:selected {{
    background: #2c3a4b; color: white; border-left: 3px solid #6ea8fe;
}}
QListWidget#nav::item:disabled {{ color: #6b7685; }}
QLabel#pageTitle {{ font-size: 15pt; font-weight: 600; color: #1f2a37; }}
QLabel#hint {{ color: #5f6b7a; }}
QLabel#warning {{
    background: #fff4e5; border: 1px solid #f0b46a; border-radius: 4px; padding: 6px 8px;
    color: #7a4100;
}}
QLabel#note {{
    background: #fdecea; border: 1px solid #f1a39a; border-radius: 4px; padding: 6px 8px;
    color: #7a1f12;
}}
QLabel#badge {{ border-radius: 9px; padding: 2px 10px; color: white; font-weight: 600; }}
QPushButton {{ padding: 5px 12px; }}
QPushButton#primary {{
    background: {ACCENT}; color: white; border: 1px solid #163e73; border-radius: 3px;
    font-weight: 600; padding: 6px 16px;
}}
QPushButton#primary:disabled {{ background: #9fb3cf; border-color: #9fb3cf; }}
QPushButton#danger {{ color: #b42318; }}
QGroupBox {{ font-weight: 600; margin-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; }}
QTableView {{ gridline-color: #e3e6ea; selection-background-color: #cfe0f7;
             selection-color: #111; alternate-background-color: #f8f9fb; }}
QTextEdit#documentEditor {{ background: white; font-size: 11.5pt; }}
"""


def apply_theme(app: QApplication) -> None:
    """Fusion style, light palette, slightly larger base font for readability."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#f5f6f8"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#1f2328"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#f8f9fb"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#1f2328"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#eef0f3"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#1f2328"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#ffffe1"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#1f2328"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#8a94a3"))
    app.setPalette(palette)
    font = QFont(app.font())
    font.setPointSizeF(max(font.pointSizeF(), 10.0))
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)
