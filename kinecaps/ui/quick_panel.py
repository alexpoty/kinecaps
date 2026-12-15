"""Quick settings: the handful of controls people actually touch, in human units."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QButtonGroup, QFontComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..core.model import Style
from .style_panel import ColorButton

ANIMS = [("none", "None"), ("fade", "Fade"), ("pop", "Pop"), ("slide_up", "Slide up"),
         ("blur_in", "Blur in"), ("bounce", "Jump"), ("typewriter", "Typewriter"), ("drop", "Drop")]

SPEEDS = {  # name -> (in_duration, ease, stagger, out_duration)
    "smooth": (0.42, "out_quint", 0.07, 0.18),
    "crisp": (0.26, "out_expo", 0.04, 0.12),
    "energy": (0.18, "out_back", 0.03, 0.08),
}
SPEED_LABELS = [("smooth", "Smooth"), ("crisp", "Crisp"), ("energy", "Energetic")]
POSITIONS = [(0.2, "Top"), (0.5, "Center"), (0.72, "Bottom")]


def _chips(items, parent_layout, cols=4):
    grp = QButtonGroup()
    grp.setExclusive(True)
    grid = QGridLayout()
    grid.setSpacing(6)
    btns = {}
    for i, (key, label) in enumerate(items):
        b = QPushButton(label)
        b.setObjectName("chip")
        b.setCheckable(True)
        grp.addButton(b)
        grid.addWidget(b, i // cols, i % cols)
        btns[key] = b
    parent_layout.addLayout(grid)
    return grp, btns


def _row(label, widget):
    h = QHBoxLayout()
    lab = QLabel(label)
    lab.setFixedWidth(118)
    h.addWidget(lab)
    h.addWidget(widget, 1)
    return h


class QuickPanel(QWidget):
    changed = Signal(str)   # path (or "*" for several)

    def __init__(self, style: Style, canvas_h_getter):
        super().__init__()
        self.style = style
        self._h = canvas_h_getter
        self._lock = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        self.font = QFontComboBox()
        self.font.currentFontChanged.connect(self._font)
        v.addLayout(_row("Font", self.font))

        self.size = QSpinBox()
        self.size.setRange(8, 600)
        self.size.setSuffix(" px")
        self.size.valueChanged.connect(self._size)
        self.words = QSpinBox()
        self.words.setRange(1, 12)
        self.words.valueChanged.connect(self._words)
        h = QHBoxLayout()
        h.addLayout(_row("Size", self.size), 1)
        lw = QLabel("Words per phrase")
        h.addWidget(lw)
        h.addWidget(self.words)
        v.addLayout(h)

        self.c_text = ColorButton()
        self.c_text.changed.connect(lambda c: self._set("text.fill.color", c))
        self.c_active = ColorButton()
        self.c_active.changed.connect(lambda c: self._set("active.color", c))
        self.c_acc1 = ColorButton()
        self.c_acc1.changed.connect(lambda c: self._set("accent.fill.color", c))
        self.c_acc2 = ColorButton()
        self.c_acc2.changed.connect(lambda c: self._set("accent.fill.color2", c))
        v.addLayout(_row("Text color", self.c_text))
        v.addLayout(_row("Spoken word", self.c_active))
        acc = QHBoxLayout()
        acc.addWidget(self.c_acc1)
        acc.addWidget(self.c_acc2)
        w = QWidget()
        w.setLayout(acc)
        acc.setContentsMargins(0, 0, 0, 0)
        v.addLayout(_row("Accent (gradient)", w))

        v.addWidget(self._section("Entrance animation"))
        self.g_anim, self.b_anim = _chips(ANIMS, v)
        self.g_anim.buttonClicked.connect(self._anim)
        v.addWidget(self._section("Motion feel"))
        self.g_speed, self.b_speed = _chips(SPEED_LABELS, v, cols=3)
        self.g_speed.buttonClicked.connect(self._speed)
        v.addWidget(self._section("Position"))
        self.g_pos, self.b_pos = _chips([(str(y), n) for y, n in POSITIONS], v, cols=3)
        self.g_pos.buttonClicked.connect(self._pos)
        self.load(style)

    def _section(self, text):
        lab = QLabel(text.upper())
        lab.setObjectName("section")
        return lab

    # ---- writing
    def _set(self, path, value):
        if self._lock:
            return
        obj = self.style
        parts = path.split(".")
        for p in parts[:-1]:
            obj = getattr(obj, p)
        setattr(obj, parts[-1], value)
        self.changed.emit(path)

    def _font(self, f):
        if self._lock:
            return
        self.style.text.font = f.family()
        self.changed.emit("text.font")

    def _size(self, px):
        self._set("text.size", round(px / max(1, self._h()), 4))

    def _words(self, n):
        self._set("segmentation.max_words", int(n))

    def _anim(self, btn):
        key = next(k for k, b in self.b_anim.items() if b is btn)
        self._set("anim.in_type", key)

    def _speed(self, btn):
        if self._lock:
            return
        key = next(k for k, b in self.b_speed.items() if b is btn)
        d, e, s, od = SPEEDS[key]
        a = self.style.anim
        a.in_duration, a.in_ease, a.stagger, a.out_duration = d, e, s, od
        self.style.accent.punch_scale = 1.15 if key == "energy" else 1.06
        self.changed.emit("anim.in_ease")

    def _pos(self, btn):
        key = next(k for k, b in self.b_pos.items() if b is btn)
        self._set("layout.pos_y", float(key))

    # ---- reading
    def load(self, style: Style):
        self.style = style
        self._lock = True
        try:
            self.font.setCurrentFont(QFont(style.text.font))
            self.size.setValue(int(round(style.text.size * self._h())))
            self.words.setValue(style.segmentation.max_words)
            self.c_text.set_color(style.text.fill.color)
            self.c_active.set_color(style.active.color)
            self.c_acc1.set_color(style.accent.fill.color)
            self.c_acc2.set_color(style.accent.fill.color2)
            for k, b in self.b_anim.items():
                b.setChecked(k == style.anim.in_type)
            sp = min(SPEEDS, key=lambda k: abs(SPEEDS[k][0] - style.anim.in_duration))
            for k, b in self.b_speed.items():
                b.setChecked(k == sp)
            near = min(POSITIONS, key=lambda p: abs(p[0] - style.layout.pos_y))
            for k, b in self.b_pos.items():
                b.setChecked(abs(float(k) - near[0]) < 1e-6 and abs(near[0] - style.layout.pos_y) < 0.08)
        finally:
            self._lock = False
