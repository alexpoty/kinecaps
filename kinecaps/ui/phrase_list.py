"""List of caption cards: edit text, times, seek / split at cursor / join with next / delete."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from . import theme


def _act(text, tip, color=None):
    b = QPushButton(text)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet(f"QPushButton{{background:transparent;border:none;padding:2px 6px;color:{color or theme.DIM};"
                    f"font-weight:600}} QPushButton:hover{{color:{theme.TEXT}}}")
    return b


class TimeBox(QDoubleSpinBox):
    def __init__(self):
        super().__init__()
        self.setDecimals(3)
        self.setRange(0, 360000)
        self.setSingleStep(0.04)
        self.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.setFixedWidth(74)
        self.setKeyboardTracking(False)


class PhraseCard(QFrame):
    def __init__(self, owner: "PhraseList", idx: int):
        super().__init__()
        self.owner, self.idx = owner, idx
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        top = QHBoxLayout()
        self.num = QLabel(str(idx + 1))
        self.num.setObjectName("dim")
        self.num.setFixedWidth(26)
        self.edit = QLineEdit()
        self.edit.editingFinished.connect(self._text_done)
        top.addWidget(self.num)
        top.addWidget(self.edit, 1)
        v.addLayout(top)
        bot = QHBoxLayout()
        bot.setSpacing(4)
        bot.addSpacing(26)
        self.s = TimeBox()
        self.e = TimeBox()
        self.s.valueChanged.connect(lambda val: owner.timeEdited.emit(self.idx, val, None))
        self.e.valueChanged.connect(lambda val: owner.timeEdited.emit(self.idx, None, val))
        b_s = _act("⌖", "Start = playhead")
        b_s.clicked.connect(lambda: owner.timeEdited.emit(self.idx, owner.playhead(), None))
        b_e = _act("⌖", "End = playhead")
        b_e.clicked.connect(lambda: owner.timeEdited.emit(self.idx, None, owner.playhead()))
        lab_s, lab_e = QLabel("from"), QLabel("to")
        lab_s.setObjectName("dim")
        lab_e.setObjectName("dim")
        for w in (lab_s, self.s, b_s, lab_e, self.e, b_e):
            bot.addWidget(w)
        bot.addStretch(1)
        b_seek = _act("▶ seek", "Jump to this phrase", theme.ACCENT)
        b_seek.clicked.connect(lambda: owner.seekTo.emit(self.idx))
        b_split = _act("✂ split", "Split at the text cursor (or in half)", theme.ACCENT)
        b_split.clicked.connect(self._split)
        self.b_join = _act("⊕ join next", "Join with the next phrase", "#b388ff")
        self.b_join.clicked.connect(lambda: owner.joinNext.emit(self.idx))
        b_del = _act("🗑", "Delete phrase", theme.ERR)
        b_del.clicked.connect(lambda: owner.deleted.emit(self.idx))
        for w in (b_seek, b_split, self.b_join, b_del):
            bot.addWidget(w)
        v.addLayout(bot)
        self.set_active(False)

    def set_data(self, text: str, start: float, end: float, warn: bool, last: bool):
        for w in (self.s, self.e):
            w.blockSignals(True)
        if not self.edit.hasFocus():
            self.edit.setText(text)
        self.s.setValue(start)
        self.e.setValue(end)
        for w in (self.s, self.e):
            w.blockSignals(False)
        self.num.setText(("⚠ " if warn else "") + str(self.idx + 1))
        self.num.setToolTip("Contains low-confidence words" if warn else "")
        self.b_join.setEnabled(not last)

    def set_active(self, on: bool):
        bc = theme.ACCENT if on else theme.SURFACE
        self.setStyleSheet(f"QFrame#card{{background:{theme.RAISED if on else theme.SURFACE};"
                           f"border:1px solid {bc};border-radius:10px}}")

    def _text_done(self):
        self.owner.textEdited.emit(self.idx, self.edit.text())

    def _split(self):
        text = self.edit.text()
        cur = self.edit.cursorPosition()
        n_before = len(text[:cur].split())
        n_total = len(text.split())
        if n_before <= 0 or n_before >= n_total:
            n_before = max(1, n_total // 2)
        self.owner.splitAt.emit(self.idx, n_before)


class PhraseList(QScrollArea):
    textEdited = Signal(int, str)
    timeEdited = Signal(int, object, object)   # idx, start|None, end|None
    seekTo = Signal(int)
    splitAt = Signal(int, int)                 # idx, number of words that stay in the first part
    joinNext = Signal(int)
    deleted = Signal(int)

    def __init__(self, playhead_getter):
        super().__init__()
        self.playhead = playhead_getter
        self.setWidgetResizable(True)
        self.inner = QWidget()
        self.inner.setObjectName("panel")
        self.lay = QVBoxLayout(self.inner)
        self.lay.setContentsMargins(10, 10, 10, 10)
        self.lay.setSpacing(8)
        self.lay.addStretch(1)
        self.setWidget(self.inner)
        self.cards: list[PhraseCard] = []
        self.active = -1

    def set_phrases(self, phrases):
        n = len(phrases)
        while len(self.cards) < n:
            c = PhraseCard(self, len(self.cards))
            self.lay.insertWidget(self.lay.count() - 1, c)
            self.cards.append(c)
        while len(self.cards) > n:
            c = self.cards.pop()
            c.setParent(None)
            c.deleteLater()
        for i, p in enumerate(phrases):
            warn = any(w.prob < 0.5 for w in p.words)
            self.cards[i].set_data(" ".join(w.text for w in p.words), p.words[0].start, p.words[-1].end,
                                   warn, i == n - 1)
        if self.active >= n:
            self.active = -1

    def set_active(self, idx: int, scroll: bool = True):
        if idx == self.active:
            return
        if 0 <= self.active < len(self.cards):
            self.cards[self.active].set_active(False)
        self.active = idx
        if 0 <= idx < len(self.cards):
            self.cards[idx].set_active(True)
            if scroll:
                self.ensureWidgetVisible(self.cards[idx], 0, 60)

    def focus_text(self, idx: int):
        if 0 <= idx < len(self.cards):
            self.ensureWidgetVisible(self.cards[idx], 0, 60)
            self.cards[idx].edit.setFocus()
