"""Auto-generated style controls from core.schema.SCHEMA."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFontComboBox,
                               QFormLayout, QGroupBox, QHBoxLayout, QLineEdit, QPushButton,
                               QScrollArea, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ..core.model import Style, get_path, set_path
from ..core.schema import SCHEMA


class ColorButton(QPushButton):
    changed = Signal(str)

    def __init__(self):
        super().__init__()
        self._c = "#FFFFFF"
        self.setFixedHeight(24)
        self.clicked.connect(self._pick)

    def set_color(self, c: str):
        self._c = c
        q = QColor(c)
        fg = "#000" if q.lightnessF() > 0.55 else "#fff"
        self.setText(c.upper())
        self.setStyleSheet(f"background:{c}; color:{fg}; border:1px solid #555; border-radius:4px;")

    def _pick(self):
        c = QColorDialog.getColor(QColor(self._c), self, "Color")
        if c.isValid():
            self.set_color(c.name())
            self.changed.emit(c.name())


class FloatSlider(QWidget):
    changed = Signal(float)

    def __init__(self, mn, mx, step, dec):
        super().__init__()
        self.mn, self.step = mn, step
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, int(round((mx - mn) / step)))
        self.spin = QDoubleSpinBox()
        self.spin.setRange(mn, mx)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(dec)
        self.spin.setFixedWidth(78)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self._lock = False

    def set_value(self, v: float):
        self._lock = True
        self.spin.setValue(v)
        self.slider.setValue(int(round((v - self.mn) / self.step)))
        self._lock = False

    def _from_slider(self, i):
        if self._lock:
            return
        v = self.mn + i * self.step
        self._lock = True
        self.spin.setValue(v)
        self._lock = False
        self.changed.emit(v)

    def _from_spin(self, v):
        if self._lock:
            return
        self._lock = True
        self.slider.setValue(int(round((v - self.mn) / self.step)))
        self._lock = False
        self.changed.emit(v)


class StylePanel(QTabWidget):
    """Emits changed(path) after writing the new value into self.style."""
    changed = Signal(str)

    def __init__(self, style: Style):
        super().__init__()
        self.style = style
        self._setters: dict[str, callable] = {}
        for tab, groups in SCHEMA:
            page = QWidget()
            v = QVBoxLayout(page)
            for gname, items in groups:
                gb = QGroupBox(gname)
                form = QFormLayout(gb)
                form.setLabelAlignment(Qt.AlignRight)
                for path, label, kind, opt in items:
                    form.addRow(label, self._make(path, kind, opt))
                v.addWidget(gb)
            v.addStretch(1)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setWidget(page)
            self.addTab(sc, tab)
        self.load(style)

    def _emit(self, path, value):
        set_path(self.style, path, value)
        self.changed.emit(path)

    def _make(self, path, kind, opt):
        if kind == "float":
            dec = opt.get("dec", 3 if opt.get("step", 0.01) < 0.01 else 2)
            w = FloatSlider(opt.get("min", 0), opt.get("max", 1), opt.get("step", 0.01), dec)
            w.changed.connect(lambda v, p=path: self._emit(p, float(v)))
            self._setters[path] = w.set_value
        elif kind == "int":
            w = QSpinBox()
            w.setRange(opt.get("min", 0), opt.get("max", 100))
            w.setSingleStep(opt.get("step", 1))
            w.valueChanged.connect(lambda v, p=path: self._emit(p, int(v)))
            self._setters[path] = lambda v, w=w: w.setValue(int(v))
        elif kind == "bool":
            w = QCheckBox()
            w.toggled.connect(lambda v, p=path: self._emit(p, bool(v)))
            self._setters[path] = lambda v, w=w: w.setChecked(bool(v))
        elif kind == "color":
            w = ColorButton()
            w.changed.connect(lambda v, p=path: self._emit(p, v))
            self._setters[path] = w.set_color
        elif kind == "font":
            w = QFontComboBox()
            w.currentFontChanged.connect(lambda f, p=path: self._emit(p, f.family()))
            self._setters[path] = lambda v, w=w: w.setCurrentFont(QFont(v))
        elif kind == "choice":
            w = QComboBox()
            for val, lab in opt["items"]:
                w.addItem(lab, val)
            w.currentIndexChanged.connect(lambda i, w=w, p=path: self._emit(p, w.itemData(i)))

            def setter(v, w=w):
                i = w.findData(v)
                w.setCurrentIndex(max(0, i))
            self._setters[path] = setter
        else:
            w = QLineEdit()
            w.editingFinished.connect(lambda w=w, p=path: self._emit(p, w.text()))
            self._setters[path] = lambda v, w=w: w.setText(str(v))
        w.setProperty("kc_path", path)
        return w

    def load(self, style: Style):
        self.style = style
        self._block(True)
        try:
            for path, setter in self._setters.items():
                setter(get_path(style, path))
        finally:
            self._block(False)

    def _block(self, on: bool):
        for w in self.findChildren(QWidget):
            if w.property("kc_path") is not None:
                w.blockSignals(on)
