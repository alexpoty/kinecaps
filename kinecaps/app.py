"""KineCaps entry point:  python -m kinecaps.app"""
import sys

from PySide6.QtGui import QPalette, QColor
from PySide6.QtWidgets import QApplication


def _dark(app: QApplication):
    app.setStyle("Fusion")
    p = QPalette()
    for role, c in ((QPalette.Window, "#232327"), (QPalette.WindowText, "#e8e8ea"),
                    (QPalette.Base, "#1a1a1d"), (QPalette.AlternateBase, "#2a2a2f"),
                    (QPalette.Text, "#e8e8ea"), (QPalette.Button, "#2e2e34"),
                    (QPalette.ButtonText, "#e8e8ea"), (QPalette.Highlight, "#e0533d"),
                    (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#2e2e34"),
                    (QPalette.ToolTipText, "#e8e8ea"), (QPalette.PlaceholderText, "#808088")):
        p.setColor(role, QColor(c))
    app.setPalette(p)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("KineCaps")
    app.setOrganizationName("KineCaps")
    from .ui import theme
    theme.apply(app)
    from .core.fonts import load_bundled_fonts
    load_bundled_fonts()
    from .ui.main_window import MainWindow
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
