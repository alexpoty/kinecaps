"""Editable word list: fix recognition errors, timings, accents and phrase breaks."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLineEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core.model import Word

COLS = ["Word", "Start", "End", "Accent", "New phrase"]


class WordsTable(QWidget):
    changed = Signal()          # words list edited
    seek = Signal(float)        # user wants preview at time

    def __init__(self):
        super().__init__()
        self.words: list[Word] = []
        v = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText("Find…")
        self.repl = QLineEdit()
        self.repl.setPlaceholderText("Replace with…")
        b_repl = QPushButton("Replace all")
        b_repl.clicked.connect(self._replace_all)
        bar.addWidget(self.find)
        bar.addWidget(self.repl)
        bar.addWidget(b_repl)
        v.addLayout(bar)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._item_changed)
        self.table.cellDoubleClicked.connect(self._dbl)
        v.addWidget(self.table, 1)

        bar2 = QHBoxLayout()
        for text, fn in (("Delete", self._delete), ("Insert after", self._insert),
                         ("Merge with next", self._merge)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar2.addWidget(b)
        v.addLayout(bar2)
        self._lock = False

    def set_words(self, words: list[Word]):
        self.words = words
        self._lock = True
        self.table.setRowCount(len(words))
        for r, w in enumerate(words):
            self.table.setItem(r, 0, QTableWidgetItem(w.text))
            self.table.setItem(r, 1, QTableWidgetItem(f"{w.start:.2f}"))
            self.table.setItem(r, 2, QTableWidgetItem(f"{w.end:.2f}"))
            for c, val in ((3, w.accent), (4, w.new_phrase)):
                it = QTableWidgetItem()
                it.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                it.setCheckState(Qt.Checked if val else Qt.Unchecked)
                self.table.setItem(r, c, it)
            if w.prob < 0.5:
                self.table.item(r, 0).setBackground(Qt.darkRed)
        self._lock = False

    def highlight_time(self, t: float):
        for r, w in enumerate(self.words):
            if w.start <= t < w.end:
                if self.table.currentRow() != r:
                    self._lock = True
                    self.table.setCurrentCell(r, 0)
                    self._lock = False
                return

    def _item_changed(self, it: QTableWidgetItem):
        if self._lock:
            return
        r, c = it.row(), it.column()
        if r >= len(self.words):
            return
        w = self.words[r]
        try:
            if c == 0:
                w.text = it.text().strip()
            elif c == 1:
                w.start = float(it.text().replace(",", "."))
            elif c == 2:
                w.end = float(it.text().replace(",", "."))
            elif c == 3:
                w.accent = it.checkState() == Qt.Checked
            elif c == 4:
                w.new_phrase = it.checkState() == Qt.Checked
        except ValueError:
            self.set_words(self.words)
            return
        self.changed.emit()

    def _dbl(self, r, c):
        if 0 <= r < len(self.words) and c in (0, 1, 2):
            self.seek.emit(self.words[r].start + 0.01)

    def _rows(self):
        return sorted({i.row() for i in self.table.selectedIndexes()})

    def _delete(self):
        for r in reversed(self._rows()):
            del self.words[r]
        self.set_words(self.words)
        self.changed.emit()

    def _insert(self):
        rows = self._rows()
        r = rows[-1] if rows else len(self.words) - 1
        if r < 0:
            self.words.append(Word("word", 0.0, 0.5))
        else:
            w = self.words[r]
            nxt = self.words[r + 1].start if r + 1 < len(self.words) else w.end + 0.4
            self.words.insert(r + 1, Word("word", w.end, max(w.end + 0.1, nxt)))
        self.set_words(self.words)
        self.changed.emit()

    def _merge(self):
        rows = self._rows()
        if not rows or rows[0] + 1 >= len(self.words):
            return
        r = rows[0]
        a, b = self.words[r], self.words[r + 1]
        a.text = f"{a.text} {b.text}"
        a.end = b.end
        del self.words[r + 1]
        self.set_words(self.words)
        self.changed.emit()

    def _replace_all(self):
        f, t = self.find.text(), self.repl.text()
        if not f:
            return
        for w in self.words:
            if f in w.text:
                w.text = w.text.replace(f, t)
        self.set_words(self.words)
        self.changed.emit()
