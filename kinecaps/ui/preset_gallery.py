"""Grid of preset cards with a rendered thumbnail that animates on hover."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QWidget

from ..core.model import Style, Word
from ..core.render import Renderer
from ..core.segment import split_phrases
from . import theme

_WORDS = [("Subtitles", 0.0, 0.55), ("that", 0.6, 0.95), ("hook", 1.0, 1.6)]
_LOOP = 2.2
TW, TH = 150, 110   # card size


def _bg(w, h) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor("#2b3448"))
    g.setColorAt(1, QColor("#6b5446"))
    p.fillRect(img.rect(), g)
    p.end()
    return img


class PresetCard(QWidget):
    clicked = Signal(str)

    def __init__(self, key: str, style: Style, removable: bool):
        super().__init__()
        self.key, self.style, self.removable = key, style, removable
        self.setFixedSize(TW, TH)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(style.name)
        self.selected = False
        st = style.clone()
        st.layout.pos_y = 0.5
        st.layout.max_width = 0.9
        st.text.size = 0.16
        st.segmentation.max_words = 3
        st.segmentation.max_chars = 40
        st.segmentation.pause_split = 9
        ws = [Word(a, b, c) for a, b, c in _WORDS]
        ws[0].accent = True
        ph = split_phrases(ws, st)
        if ph:
            ph[-1].end = _LOOP
        dpr = 2
        self.r = Renderer(st, ph, (TW - 8) * dpr, (TH - 28) * dpr, 30)
        self.bg = _bg(self.r.width, self.r.height)
        self.t = 1.7
        self.frame = self.r.render(self.t, self.bg)
        self.timer = QTimer(self, interval=40, timeout=self._tick)

    def enterEvent(self, e):
        self.t = 0.0
        self.timer.start()

    def leaveEvent(self, e):
        self.timer.stop()
        self.t = 1.7
        self.frame = self.r.render(self.t, self.bg)
        self.update()

    def _tick(self):
        self.t = (self.t + 0.04) % _LOOP
        self.frame = self.r.render(self.t, self.bg)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.key)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0.5, 0.5, TW - 1, TH - 1)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, QColor(theme.RAISED))
        img_r = QRectF(4, 4, TW - 8, TH - 28)
        clip = QPainterPath()
        clip.addRoundedRect(img_r, 7, 7)
        p.save()
        p.setClipPath(clip)
        p.drawImage(img_r, self.frame)
        p.restore()
        p.setPen(QColor(theme.TEXT if self.selected else theme.DIM))
        f = p.font()
        f.setPixelSize(11)
        f.setBold(self.selected)
        p.setFont(f)
        name = p.fontMetrics().elidedText(self.style.name, Qt.ElideRight, TW - 14)
        p.drawText(QRectF(7, TH - 22, TW - 14, 18), Qt.AlignLeft | Qt.AlignVCenter, name)
        pen = QPen(QColor(theme.ACCENT if self.selected else theme.LINE), 2 if self.selected else 1)
        p.setPen(pen)
        p.drawPath(path)
        p.end()


class PresetGallery(QWidget):
    picked = Signal(str)   # key (file path)

    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        self.cards: list[PresetCard] = []

    def set_presets(self, items: list[tuple[str, Style, bool]], selected: str | None = None):
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        cols = 3
        for i, (key, st, removable) in enumerate(items):
            c = PresetCard(key, st, removable)
            c.clicked.connect(self._on_click)
            self.grid.addWidget(c, i // cols, i % cols)
            self.cards.append(c)
        self.select(selected)

    def select(self, key: str | None):
        for c in self.cards:
            c.selected = c.key == key
            c.update()

    def _on_click(self, key):
        self.select(key)
        self.picked.emit(key)
