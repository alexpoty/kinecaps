"""Live preview canvas. Drag the text to move it."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget


class PreviewCanvas(QWidget):
    moved = Signal(float, float)   # new pos_x, pos_y (0..1)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(240, 240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.aspect = 9 / 16
        self.overlay: QImage | None = None
        self.background: QImage | None = None
        self.bg_mode = "gradient"    # gradient | checker | image
        self._drag = False

    def target_rect(self) -> QRectF:
        w, h = self.width(), self.height()
        if w / max(1, h) > self.aspect:
            rh = h - 8
            rw = rh * self.aspect
        else:
            rw = w - 8
            rh = rw / self.aspect
        return QRectF((w - rw) / 2, (h - rh) / 2, rw, rh)

    def render_size(self) -> tuple[int, int]:
        r = self.target_rect()
        dpr = self.devicePixelRatioF()
        return max(16, int(r.width() * dpr)), max(16, int(r.height() * dpr))

    def set_overlay(self, img: QImage):
        self.overlay = img
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1b1b1f"))
        r = self.target_rect()
        if self.bg_mode == "image" and self.background is not None and not self.background.isNull():
            bg = self.background
            # cover-fit
            s = max(r.width() / bg.width(), r.height() / bg.height())
            sw, sh = r.width() / s, r.height() / s
            src = QRectF((bg.width() - sw) / 2, (bg.height() - sh) / 2, sw, sh)
            p.drawImage(r, bg, src)
        elif self.bg_mode == "checker":
            tile = QPixmap(32, 32)
            tile.fill(QColor("#9a9a9a"))
            tp = QPainter(tile)
            tp.fillRect(0, 0, 16, 16, QColor("#c8c8c8"))
            tp.fillRect(16, 16, 16, 16, QColor("#c8c8c8"))
            tp.end()
            p.save()
            p.setClipRect(r)
            p.drawTiledPixmap(r, tile)
            p.restore()
        else:
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            g.setColorAt(0, QColor("#3c4a63"))
            g.setColorAt(0.6, QColor("#7a6a6a"))
            g.setColorAt(1, QColor("#b98a5f"))
            p.fillRect(r, g)
        if self.overlay is not None:
            p.drawImage(r, self.overlay)
        p.setPen(QColor(255, 255, 255, 40))
        p.drawRect(r)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = True
            self._emit_pos(e.position())

    def mouseMoveEvent(self, e):
        if self._drag:
            self._emit_pos(e.position())

    def mouseReleaseEvent(self, e):
        self._drag = False

    def _emit_pos(self, pt: QPointF):
        r = self.target_rect()
        x = min(1.0, max(0.0, (pt.x() - r.left()) / r.width()))
        y = min(1.0, max(0.0, (pt.y() - r.top()) / r.height()))
        self.moved.emit(round(x, 3), round(y, 3))
