"""Bottom timeline: waveform + caption blocks. Click/drag to scrub, drag block edges to retime,
Ctrl/Cmd+wheel to zoom, wheel to scroll."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import theme

RULER = 18
EDGE = 6


class Timeline(QWidget):
    seek = Signal(float)
    selected = Signal(int)
    edgeDragged = Signal(int, object, object, bool)   # idx, start|None, end|None, finished

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(110)
        self.setMouseTracking(True)
        self.env: np.ndarray | None = None   # waveform envelope, 100 values per second
        self.env_offset = 0.0
        self.spans: list[tuple[float, float, bool]] = []   # start, end, warn
        self.duration = 10.0
        self.t = 0.0
        self.pps = None          # pixels per second (None = fit)
        self.x0 = 0.0            # scroll, seconds at left edge
        self.active = -1
        self._drag = None

    # ---- data
    def set_envelope(self, env: np.ndarray | None, offset: float):
        self.env, self.env_offset = env, offset
        self.update()

    def set_spans(self, spans, duration):
        self.spans, self.duration = spans, max(1.0, duration)
        self.update()

    def set_time(self, t):
        self.t = t
        k = self._pps()
        # keep playhead in view
        if t < self.x0 or t > self.x0 + self.width() / k:
            self.x0 = max(0.0, t - self.width() / k * 0.2)
        self.update()

    # ---- geometry
    def _pps(self):
        return self.pps or max(1.0, (self.width() - 2) / self.duration)

    def tx(self, t):
        return (t - self.x0) * self._pps()

    def xt(self, x):
        return self.x0 + x / self._pps()

    # ---- painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#141416"))
        k = self._pps()
        # ruler
        p.fillRect(0, 0, w, RULER, QColor(theme.SURFACE))
        step = next(s for s in (0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300) if s * k >= 60)
        p.setPen(QColor(theme.DIM))
        f = p.font()
        f.setPixelSize(10)
        p.setFont(f)
        t = math.floor(self.x0 / step) * step
        while self.tx(t) < w:
            x = self.tx(t)
            p.drawLine(int(x), RULER - 5, int(x), RULER)
            m, s = divmod(max(0.0, t), 60)
            p.drawText(int(x) + 3, RULER - 6, f"{int(m)}:{s:04.1f}" if step < 1 else f"{int(m)}:{int(s):02d}")
            t += step
        # waveform
        mid = RULER + (h - RULER) / 2
        if self.env is not None and len(self.env):
            p.setPen(QPen(QColor("#5a5a66"), 1))
            amp = (h - RULER) / 2 - 4
            for x in range(0, w):
                ta = self.xt(x) - self.env_offset
                tb = self.xt(x + 1) - self.env_offset
                ia, ib = int(ta * 100), max(int(tb * 100), int(ta * 100) + 1)
                if ib <= 0 or ia >= len(self.env):
                    continue
                v = float(self.env[max(0, ia):min(len(self.env), ib)].max())
                p.drawLine(x, int(mid - v * amp), x, int(mid + v * amp))
        # caption blocks
        for i, (s, e, warn) in enumerate(self.spans):
            x1, x2 = self.tx(s), self.tx(e)
            if x2 < 0 or x1 > w:
                continue
            r = QRectF(x1, RULER + 6, max(2.0, x2 - x1), h - RULER - 12)
            path = QPainterPath()
            path.addRoundedRect(r, 5, 5)
            act = i == self.active
            c = QColor(theme.ACCENT)
            c.setAlpha(150 if act else 70)
            p.fillPath(path, c)
            p.setPen(QPen(QColor(theme.ACCENT if act else "#a0503f"), 1.5 if act else 1))
            p.drawPath(path)
            if warn:
                p.setPen(QColor("#ffc107"))
                p.drawText(QRectF(x1 + 2, RULER + 6, 14, 14), Qt.AlignCenter, "⚠")
        # playhead
        x = self.tx(self.t)
        p.setPen(QPen(QColor(theme.TEXT), 1.5))
        p.drawLine(int(x), 0, int(x), h)
        p.end()

    # ---- interaction
    def _hit(self, x):
        for i, (s, e, _) in enumerate(self.spans):
            if abs(self.tx(s) - x) <= EDGE:
                return i, "start"
            if abs(self.tx(e) - x) <= EDGE:
                return i, "end"
        for i, (s, e, _) in enumerate(self.spans):
            if self.tx(s) < x < self.tx(e):
                return i, "body"
        return None, None

    def mousePressEvent(self, ev):
        x, y = ev.position().x(), ev.position().y()
        i, part = self._hit(x) if y > RULER else (None, None)
        if part in ("start", "end"):
            self._drag = (i, part)
        else:
            self._drag = ("seek",)
            self.seek.emit(max(0.0, self.xt(x)))
            if part == "body":
                self.active = i
                self.selected.emit(i)

    def mouseMoveEvent(self, ev):
        x = ev.position().x()
        if self._drag and self._drag[0] == "seek":
            self.seek.emit(max(0.0, self.xt(x)))
        elif self._drag:
            i, part = self._drag
            t = max(0.0, self.xt(x))
            self.edgeDragged.emit(i, t if part == "start" else None, t if part == "end" else None, False)
        else:
            i, part = self._hit(x)
            self.setCursor(Qt.SizeHorCursor if part in ("start", "end") else Qt.ArrowCursor)

    def mouseReleaseEvent(self, ev):
        if self._drag and self._drag[0] != "seek":
            i, part = self._drag
            t = max(0.0, self.xt(ev.position().x()))
            self.edgeDragged.emit(i, t if part == "start" else None, t if part == "end" else None, True)
        self._drag = None

    def wheelEvent(self, ev):
        dy = ev.angleDelta().y() or ev.angleDelta().x()
        if ev.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            k = self._pps()
            anchor = self.xt(ev.position().x())
            self.pps = max(2.0, min(800.0, k * (1.2 if dy > 0 else 1 / 1.2)))
            self.x0 = max(0.0, anchor - ev.position().x() / self.pps)
        else:
            self.x0 = max(0.0, self.x0 - dy / 120 * 60 / self._pps())
        self.update()

    def zoom_fit(self):
        self.pps, self.x0 = None, 0.0
        self.update()
