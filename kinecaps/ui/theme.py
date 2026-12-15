"""Shared look with the Resolve Motion panel (same neutral base, own accent)."""
from PySide6.QtGui import QColor, QFont, QPalette

BG = "#1b1b1e"
SURFACE = "#242428"
RAISED = "#2c2c31"
LINE = "#34343a"
TEXT = "#e8e8ea"
DIM = "#9a9aa2"
OK = "#3ddc84"
ERR = "#ff6b5e"
ACCENT = "#e0533d"

QSS = f"""
* {{ font-size: 13px; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget#panel, QScrollArea#panel > QWidget > QWidget {{ background: {SURFACE}; }}
QScrollArea {{ border: none; background: transparent; }}
QLabel#section {{ color: {DIM}; font-size: 11px; font-weight: 600; letter-spacing: 1px; padding: 10px 0 2px 0; }}
QLabel#dim {{ color: {DIM}; font-size: 11px; }}
QLabel#brand {{ font-size: 15px; font-weight: 700; }}
QPushButton, QToolButton {{
    background: {RAISED}; border: 1px solid {LINE}; border-radius: 6px; padding: 5px 10px; }}
QPushButton:hover, QToolButton:hover {{ border-color: #4a4a52; background: #333339; }}
QPushButton:disabled {{ color: #66666e; }}
QPushButton#primary {{ background: {ACCENT}; color: #111; border: none; font-weight: 600;
    border-radius: 14px; padding: 7px 18px; }}
QPushButton#primary:hover {{ background: #ea6a55; }}
QPushButton#primary:disabled {{ background: #6b3a33; color: #222; }}
QPushButton#step {{ border-radius: 14px; padding: 6px 14px; }}
QPushButton#chip {{ border-radius: 14px; padding: 4px 12px; background: {RAISED}; }}
QPushButton#chip:checked {{ background: {ACCENT}; color: #111; border-color: {ACCENT}; font-weight: 600; }}
QPushButton#status {{ border-radius: 14px; padding: 4px 12px; background: transparent; color: {DIM}; }}
QPushButton#link {{ background: transparent; border: none; color: {DIM}; text-align: left; padding: 8px 0; font-weight: 600; }}
QPushButton#link:hover {{ color: {TEXT}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QFontComboBox {{
    background: {BG}; border: 1px solid {LINE}; border-radius: 6px; padding: 4px 6px; min-height: 18px; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE}; selection-background-color: {ACCENT}; }}
QTabWidget::pane {{ border: none; background: {SURFACE}; }}
QTabBar::tab {{ background: transparent; color: {DIM}; padding: 8px 14px; border: none; font-weight: 600; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QGroupBox {{ border: 1px solid {LINE}; border-radius: 10px; margin-top: 14px; padding: 10px 8px 6px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {DIM}; font-size: 11px; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; }}
QProgressBar {{ background: {LINE}; border: none; border-radius: 2px; max-height: 4px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QTableWidget {{ background: {BG}; border: 1px solid {LINE}; border-radius: 6px; gridline-color: {LINE}; }}
QHeaderView::section {{ background: {SURFACE}; color: {DIM}; border: none; padding: 4px; font-size: 11px; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; color: #111; }}
QSplitter::handle {{ background: {BG}; width: 6px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {LINE}; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; }}
"""


def apply(app):
    app.setStyle("Fusion")
    p = QPalette()
    for role, c in ((QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, BG),
                    (QPalette.AlternateBase, SURFACE), (QPalette.Text, TEXT), (QPalette.Button, RAISED),
                    (QPalette.ButtonText, TEXT), (QPalette.Highlight, ACCENT),
                    (QPalette.HighlightedText, "#111111"), (QPalette.ToolTipBase, RAISED),
                    (QPalette.ToolTipText, TEXT), (QPalette.PlaceholderText, "#6e6e76")):
        p.setColor(role, QColor(c))
    app.setPalette(p)
    f = QFont(".AppleSystemUIFont")
    if not f.exactMatch():
        f = QFont("Helvetica Neue")
    f.setPixelSize(13)
    app.setFont(f)
    app.setStyleSheet(QSS)
