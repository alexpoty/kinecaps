"""Register bundled fonts with Qt (must be called after Q(Gui)Application exists)."""
from pathlib import Path

from PySide6.QtGui import QFontDatabase

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
_loaded = False


def load_bundled_fonts() -> list[str]:
    global _loaded
    fams: list[str] = []
    if _loaded:
        return fams
    for f in sorted(FONT_DIR.glob("*.ttf")) + sorted(FONT_DIR.glob("*.otf")):
        i = QFontDatabase.addApplicationFont(str(f))
        if i >= 0:
            fams += QFontDatabase.applicationFontFamilies(i)
    _loaded = True
    return fams
