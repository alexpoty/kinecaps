"""Main KineCaps window.

Layout (inspired by caption editors):
  top bar      : brand · source · Resolve status · Transcribe(⚙) · undo/redo · find · to-check · ⋯ · Send to Resolve
  left column  : preview + transport, then tabs Style (gallery + Quick settings + Advanced) | Format | Words
  right column : caption cards (edit text/time, seek, split, join next, delete)
  bottom       : timeline with waveform and caption blocks (drag edges to retime)
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import subprocess
import time
import traceback
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSettings, QStandardPaths, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSplitter,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget)

from ..core import hub
from ..core import transcribe as tr
from ..core.export import export_srt, ffmpeg_exe, render_overlay
from ..core.model import Style, Word, words_from_json, words_to_json
from ..core.render import Renderer
from ..core.resolve_bridge import ResolveBridge
from ..core.schema import RESEGMENT_PATHS
from ..core.segment import freeze, retime, set_phrase_text, split_phrases
from . import theme
from .phrase_list import PhraseList
from .preset_gallery import PresetGallery
from .preview import PreviewCanvas
from .quick_panel import QuickPanel
from .style_panel import StylePanel
from .timeline import Timeline
from .words_table import WordsTable

PKG = Path(__file__).resolve().parent.parent
BUILTIN_PRESETS = PKG / "presets"

FORMATS = [
    ("9:16 · 1080×1920", 1080, 1920),
    ("16:9 · 1920×1080", 1920, 1080),
    ("1:1 · 1080×1080", 1080, 1080),
    ("4:5 · 1080×1350", 1080, 1350),
    ("16:9 · 3840×2160", 3840, 2160),
]

DEMO = ("Hey everyone today I will show you how to make stunning animated subtitles "
        "right inside DaVinci Resolve in just 5 minutes")


def user_dir() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or str(Path.home() / ".kinecaps")
    p = Path(base)
    (p / "presets").mkdir(parents=True, exist_ok=True)
    return p


def demo_words() -> list[Word]:
    out, t = [], 0.3
    for w in DEMO.split():
        d = 0.14 + 0.045 * len(w)
        out.append(Word(w, t, t + d))
        t += d + 0.06
    return out


def _section(text):
    lab = QLabel(text.upper())
    lab.setObjectName("section")
    return lab


class Worker(QThread):
    progress = Signal(float, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *a, **kw):
        super().__init__()
        self.fn, self.a, self.kw = fn, a, kw
        self.cancel = False

    def run(self):
        try:
            res = self.fn(*self.a, progress=lambda f, m: self.progress.emit(f, m),
                          cancelled=lambda: self.cancel, **self.kw)
            self.done.emit(res)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(str(e))


def _envelope(path: str, progress=None, cancelled=None) -> np.ndarray:
    """Peak envelope, 100 values per second, normalised 0..1."""
    out = subprocess.run([ffmpeg_exe(), "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "2000",
                          "-f", "s16le", "-"], capture_output=True, timeout=600)
    a = np.abs(np.frombuffer(out.stdout, dtype=np.int16).astype(np.float32))
    n = len(a) // 20
    if n == 0:
        return np.zeros(1, np.float32)
    env = a[: n * 20].reshape(n, 20).max(axis=1)
    top = float(np.percentile(env, 99.5)) or 1.0
    return np.clip(env / top, 0, 1) ** 0.7


class RecognizeSettings(QDialog):
    def __init__(self, parent, engines, offset):
        super().__init__(parent)
        self.setWindowTitle("Transcription settings")
        f = QFormLayout(self)
        self.engine = QComboBox()
        for e in engines or ["(not installed)"]:
            self.engine.addItem(e)
        self.model = QComboBox()
        self.model.addItems(tr.MODELS)
        self.lang = QComboBox()
        for code, name in tr.LANGS:
            self.lang.addItem(name, code)
        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText("names, brands, terms")
        self.offset = QDoubleSpinBox()
        self.offset.setRange(-36000, 36000)
        self.offset.setDecimals(2)
        self.offset.setSuffix(" s")
        self.offset.setValue(offset)
        f.addRow("Engine", self.engine)
        f.addRow("Model", self.model)
        f.addRow("Language", self.lang)
        f.addRow("Prompt", self.prompt)
        f.addRow("File starts on timeline at", self.offset)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        f.addRow(bb)


def _tool(text, tip, fn):
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.clicked.connect(fn)
    return b


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        from kinecaps import __version__
        self.setWindowTitle(f"KineCaps v{__version__}")
        self.resize(1480, 940)
        self.bridge = ResolveBridge()
        self.settings = QSettings("KineCaps", "KineCaps")
        self.out_dir = self.settings.value("out_dir", str(Path.home() / "Movies" / "KineCaps" / "Exports"))
        self.hub_folder: str | None = None  # folder of the Motion project this window was opened with
        self.style = self._load_builtin_first()
        self.preset_key: str | None = None
        self.words: list[Word] = demo_words()
        self.manual = False           # phrases edited by hand -> keep grouping
        self.phrases = []
        self.media_path: str | None = None
        self.media_offset = 0.0
        self.canvas_w, self.canvas_h, self.fps = 1080, 1920, 30.0
        self.t = 0.0
        self.worker: Worker | None = None
        self.env_worker: Worker | None = None
        self._play_clock = None
        self._bg_cache_t = None
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._dragging = False
        self._pv_scale = 1.0
        self._render_ms = 0.0

        self.rec = RecognizeSettings(self, tr.available_engines(), 0.0)
        de = tr.default_engine()
        if de:
            self.rec.engine.setCurrentText(de)

        self.preview = PreviewCanvas()
        self.preview.moved.connect(self._on_drag)
        self.renderer = Renderer(self.style, [], 100, 100, self.fps)

        self._redraw_timer = QTimer(self, singleShot=True, interval=15, timeout=self._redraw)
        self._play_timer = QTimer(self, interval=16, timeout=self._tick)
        self._play_timer.setTimerType(Qt.PreciseTimer)
        self._bg_timer = QTimer(self, singleShot=True, interval=180, timeout=self._grab_bg)

        self._build_ui()
        self._init_player()
        self.resegment()
        self.refresh_presets()

    # ================================================================== UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        rv = QVBoxLayout(root)
        rv.setContentsMargins(10, 8, 10, 8)
        rv.setSpacing(8)

        # ---------- top bar
        top = QHBoxLayout()
        top.setSpacing(8)
        brand = QLabel("KineCaps")
        brand.setObjectName("brand")
        top.addWidget(brand)
        top.addSpacing(6)
        self.b_source = QPushButton("＋ Source")
        self.b_source.setObjectName("step")
        m = QMenu(self)
        m.addAction("Audio from Resolve timeline", self.audio_from_timeline)
        m.addAction("Open video or audio…", self.open_media)
        self.b_source.setMenu(m)
        top.addWidget(self.b_source)
        self.b_recognize = QPushButton("Transcribe")
        self.b_recognize.setObjectName("step")
        self.b_recognize.clicked.connect(self.recognize)
        top.addWidget(self.b_recognize)
        top.addWidget(_tool("⚙", "Model, language, prompt, offset", self.rec.exec))
        self.b_resolve = QPushButton("● Resolve not connected")
        self.b_resolve.setObjectName("status")
        self.b_resolve.setToolTip("Click to connect")
        self.b_resolve.clicked.connect(self.connect_resolve)
        top.addWidget(self.b_resolve)
        top.addStretch(1)
        self.b_undo = _tool("↶", "Undo (⌘Z)", self.undo)
        self.b_redo = _tool("↷", "Redo (⇧⌘Z)", self.redo)
        top.addWidget(self.b_undo)
        top.addWidget(self.b_redo)
        b_find = QPushButton("🔍 Find && replace")
        b_find.clicked.connect(self.find_replace)
        top.addWidget(b_find)
        self.b_check = QPushButton("⚑ 0 to check")
        self.b_check.setToolTip("Phrases with low-confidence words. Click: go to next")
        self.b_check.clicked.connect(self.next_to_check)
        top.addWidget(self.b_check)
        b_more = QPushButton("⋯")
        mm = QMenu(self)
        mm.addAction("Open project…", self.open_project)
        mm.addAction("Save project…", self.save_project)
        mm.addSeparator()
        mm.addAction("Render overlay .mov…", lambda: self.render_mov(insert=False))
        mm.addAction("Export SRT…", self.export_srt)
        mm.addAction("Output folder…", self.choose_out_dir)
        mm.addSeparator()
        mm.addAction("Re-split phrases automatically", self.auto_phrases)
        b_more.setMenu(mm)
        top.addWidget(b_more)
        self.b_insert = QPushButton("Send to Resolve")
        self.b_insert.setObjectName("primary")
        self.b_insert.clicked.connect(lambda: self.render_mov(insert=True))
        top.addWidget(self.b_insert)
        rv.addLayout(top)

        # ---------- middle
        vsplit = QSplitter(Qt.Vertical)
        hsplit = QSplitter(Qt.Horizontal)

        left = QWidget()
        left.setObjectName("panel")
        lv = QVBoxLayout(left)
        lv.setContentsMargins(10, 10, 10, 6)
        lv.setSpacing(6)
        pv_box = QWidget()
        pv_lay = QVBoxLayout(pv_box)
        pv_lay.setContentsMargins(0, 0, 0, 0)
        pv_lay.addWidget(self.preview, 1)
        tr_row = QHBoxLayout()
        tr_row.setSpacing(4)
        tr_row.addWidget(_tool("−1s", "Back 1 second", lambda: self.seek(self.t - 1)))
        tr_row.addWidget(_tool("◀ 1f", "Previous frame (←)", lambda: self.seek(self.t - 1 / self.fps)))
        self.b_play = _tool("▶", "Play / Pause (Space)", self.toggle_play)
        self.b_play.setFixedWidth(44)
        tr_row.addWidget(self.b_play)
        tr_row.addWidget(_tool("1f ▶", "Next frame (→)", lambda: self.seek(self.t + 1 / self.fps)))
        tr_row.addWidget(_tool("+1s", "Forward 1 second", lambda: self.seek(self.t + 1)))
        self.lbl_time = QLabel("0:00.00")
        self.lbl_time.setMinimumWidth(120)
        self.lbl_time.setAlignment(Qt.AlignCenter)
        tr_row.addWidget(self.lbl_time, 1)
        self.cb_bg = QComboBox()
        self.cb_bg.addItems(["BG: gradient", "BG: checker", "BG: video frame", "BG: image…"])
        self.cb_bg.currentIndexChanged.connect(self._bg_changed)
        tr_row.addWidget(self.cb_bg)
        pv_lay.addLayout(tr_row)
        left_split = QSplitter(Qt.Vertical)
        left_split.addWidget(pv_box)

        tabs = QTabWidget()
        st_page = QWidget()
        st_page.setObjectName("panel")
        sv = QVBoxLayout(st_page)
        sv.setContentsMargins(2, 0, 8, 10)
        sv.addWidget(_section("Presets · hover to preview"))
        self.gallery = PresetGallery()
        self.gallery.picked.connect(self._preset_picked)
        sv.addWidget(self.gallery)
        prow = QHBoxLayout()
        for text, fn in (("＋ Save as preset", self.save_preset), ("Delete", self.delete_preset),
                         ("Import…", self.import_preset), ("Export…", self.export_preset)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            prow.addWidget(b)
        sv.addLayout(prow)
        sv.addWidget(_section("Quick settings"))
        self.quick = QuickPanel(self.style, lambda: self.canvas_h)
        self.quick.changed.connect(self._quick_changed)
        sv.addWidget(self.quick)
        self.b_more_set = QPushButton("▸ Advanced: all parameters")
        self.b_more_set.setObjectName("link")
        self.b_more_set.clicked.connect(self._toggle_details)
        sv.addWidget(self.b_more_set)
        self.panel = StylePanel(self.style)
        self.panel.changed.connect(self._style_changed)
        self.panel.setMinimumHeight(560)
        self.panel.setVisible(False)
        sv.addWidget(self.panel)
        sv.addStretch(1)
        sc = QScrollArea()
        sc.setObjectName("panel")
        sc.setWidgetResizable(True)
        sc.setWidget(st_page)
        tabs.addTab(sc, "Style")

        fmt = QWidget()
        fmt.setObjectName("panel")
        fv = QFormLayout(fmt)
        self.cb_format = QComboBox()
        for name, w, h in FORMATS:
            self.cb_format.addItem(name, (w, h))
        self.cb_format.currentIndexChanged.connect(self._format_changed)
        fv.addRow("Frame", self.cb_format)
        self.b_outdir = QPushButton()
        self.b_outdir.clicked.connect(self.choose_out_dir)
        self._show_out_dir()
        fv.addRow("Save to", self.b_outdir)
        hint = QLabel("Drag the text in the preview to move it.\n"
                      "Space: play/pause · ←/→: frame step · ⌘Z: undo.\n"
                      "Timeline: drag phrase edges, ⌘+wheel: zoom.")
        hint.setObjectName("dim")
        fv.addRow(hint)
        tabs.addTab(fmt, "Format")
        self.words_table = WordsTable()
        self.words_table.changed.connect(self._words_table_changed)
        self.words_table.seek.connect(self.seek)
        tabs.addTab(self.words_table, "Words")
        left_split.addWidget(tabs)
        left_split.setSizes([480, 420])
        lv.addWidget(left_split, 1)
        hsplit.addWidget(left)

        right = QWidget()
        right.setObjectName("panel")
        rr = QVBoxLayout(right)
        rr.setContentsMargins(0, 0, 0, 0)
        hdr = QHBoxLayout()
        hdr.setContentsMargins(12, 6, 12, 0)
        hdr.addWidget(_section("Subtitles"))
        hdr.addStretch(1)
        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("dim")
        hdr.addWidget(self.lbl_count)
        rr.addLayout(hdr)
        self.cards = PhraseList(lambda: self.t)
        self.cards.textEdited.connect(self._card_text)
        self.cards.timeEdited.connect(lambda i, s, e: self._set_phrase_time(i, s, e, True))
        self.cards.seekTo.connect(self._seek_phrase)
        self.cards.splitAt.connect(self._split)
        self.cards.joinNext.connect(self._join)
        self.cards.deleted.connect(self._delete_phrase)
        rr.addWidget(self.cards, 1)
        hsplit.addWidget(right)
        hsplit.setSizes([640, 840])
        vsplit.addWidget(hsplit)

        self.timeline = Timeline()
        self.timeline.seek.connect(self.seek)
        self.timeline.selected.connect(lambda i: self.cards.set_active(i))
        self.timeline.edgeDragged.connect(self._set_phrase_time)
        vsplit.addWidget(self.timeline)
        vsplit.setSizes([780, 130])
        rv.addWidget(vsplit, 1)

        bot = QHBoxLayout()
        self.lbl_status = QLabel("This is demo text. Click “＋ Source” to take audio from Resolve or open a file.")
        self.lbl_status.setObjectName("dim")
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(220)
        self.b_cancel = QPushButton("Cancel")
        self.b_cancel.setEnabled(False)
        self.b_cancel.clicked.connect(self._cancel)
        bot.addWidget(self.lbl_status, 1)
        bot.addWidget(self.progress)
        bot.addWidget(self.b_cancel)
        rv.addLayout(bot)
        self.setCentralWidget(root)

        def guarded(fn):
            return lambda: None if isinstance(self.focusWidget(), (QLineEdit, QDoubleSpinBox)) else fn()

        for key, fn in ((Qt.Key_Space, self.toggle_play),
                        (Qt.Key_Left, lambda: self.seek(self.t - 1 / self.fps)),
                        (Qt.Key_Right, lambda: self.seek(self.t + 1 / self.fps))):
            QShortcut(key, self, guarded(fn))
        QShortcut(QKeySequence.Undo, self, self.undo)
        QShortcut(QKeySequence.Redo, self, self.redo)
        QShortcut(QKeySequence.Save, self, self.save_project)
        QShortcut(QKeySequence.Find, self, self.find_replace)

    def _toggle_details(self):
        vis = not self.panel.isVisible()
        self.panel.setVisible(vis)
        self.b_more_set.setText(("▾" if vis else "▸") + " Advanced: all parameters")

    # ================================================================== player
    def _init_player(self):
        self.player = None
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self.player = QMediaPlayer(self)
            self.audio_out = QAudioOutput(self)
            self.player.setAudioOutput(self.audio_out)
        except Exception:
            self.player = None

    def _set_media(self, path: str | None):
        self.media_path = path
        if self.player is not None and path:
            self.player.setSource(QUrl.fromLocalFile(path))
        self.b_source.setText("🎬 " + (os.path.basename(path) if path else "Source"))
        self.b_source.setToolTip(path or "")
        if path:
            self.timeline.set_envelope(None, 0)
            w = Worker(_envelope, path)
            w.done.connect(lambda env: self.timeline.set_envelope(env, self.media_offset))
            self.env_worker = w
            w.start()

    # ================================================================== timing
    @property
    def duration(self) -> float:
        end = max((p.end for p in self.phrases), default=1.0)
        return max(1.0, end + 0.5)

    def seek(self, t: float):
        self.t = max(0.0, min(self.duration, t))
        if self.player is not None and self.media_path:
            self.player.setPosition(int(max(0.0, self.t - self.media_offset) * 1000))
        if self._play_clock is not None:
            self._play_clock = (time.monotonic(), self.t)
        self._sync_time()
        self.schedule_redraw()
        if self.cb_bg.currentIndex() == 2:
            self._bg_timer.start()

    def _seek_phrase(self, i):
        if 0 <= i < len(self.phrases):
            self.seek(self.phrases[i].start + 0.01)

    def _sync_time(self):
        m, s = divmod(self.t, 60)
        dm, ds = divmod(self.duration, 60)
        self.lbl_time.setText(f"{int(m)}:{s:05.2f} / {int(dm)}:{ds:04.1f}")
        self.timeline.set_time(self.t)
        idx = next((i for i, p in enumerate(self.phrases) if p.start <= self.t < p.end), -1)
        if idx >= 0:
            self.cards.set_active(idx, scroll=self._play_timer.isActive())
            self.timeline.active = idx

    def toggle_play(self):
        if self._play_timer.isActive():
            self._play_timer.stop()
            self._play_clock = None
            if self.player is not None:
                self.player.pause()
            self.b_play.setText("▶")
            self.schedule_redraw()
            if self.cb_bg.currentIndex() == 2:
                self._bg_timer.start()
            return
        if self.t >= self.duration - 0.05:
            self.seek(0)
        self._play_clock = (time.monotonic(), self.t)
        if self.player is not None and self.media_path and self.t >= self.media_offset:
            self.player.setPosition(int((self.t - self.media_offset) * 1000))
            self.player.play()
        self._play_timer.start()
        self.b_play.setText("⏸")

    def _tick(self):
        if self._play_clock:
            t0, s0 = self._play_clock
            self.t = s0 + time.monotonic() - t0
            if self.player is not None and self.media_path and \
                    self.player.playbackState() == self.player.PlaybackState.PlayingState:
                pt = self.player.position() / 1000 + self.media_offset
                if abs(pt - self.t) > 0.15:
                    self._play_clock = (time.monotonic(), pt)
                    self.t = pt
        if self.t >= self.duration:
            self.t = self.duration
            self.toggle_play()
        self._sync_time()
        self._redraw()

    # ================================================================== render
    def schedule_redraw(self):
        self._redraw_timer.start()

    def _redraw(self):
        playing = self._play_timer.isActive()
        w, h = self.preview.render_size()
        if playing:
            dpr = self.preview.devicePixelRatioF()
            k = min(1.0 / dpr, 1080.0 / max(1, h)) * self._pv_scale
            w, h = max(16, int(w * k)), max(16, int(h * k))
        if (w, h) != (self.renderer.width, self.renderer.height):
            self.renderer.set_size(w, h)
        t0 = time.perf_counter()
        img = self.renderer.render(self.t)
        ms = (time.perf_counter() - t0) * 1000
        self._render_ms = self._render_ms * 0.8 + ms * 0.2
        if playing:
            if self._render_ms > 22 and self._pv_scale > 0.45:
                self._pv_scale *= 0.85
                self._render_ms = 15
            elif self._render_ms < 8 and self._pv_scale < 1.0:
                self._pv_scale = min(1.0, self._pv_scale * 1.1)
                self._render_ms = 15
        self.preview.set_overlay(img)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.schedule_redraw()

    def resegment(self):
        self.phrases = split_phrases(self.words, self.style, manual=self.manual)
        self.renderer.set_phrases(self.phrases)
        self.cards.set_phrases(self.phrases)
        self.timeline.set_spans([(p.words[0].start, p.words[-1].end, any(w.prob < 0.5 for w in p.words))
                                 for p in self.phrases], self.duration)
        n_check = sum(1 for p in self.phrases if any(w.prob < 0.5 for w in p.words))
        self.b_check.setText(f"⚑ {n_check} to check")
        self.b_check.setEnabled(n_check > 0)
        self.lbl_count.setText(f"{len(self.phrases)} phrases · {len(self.words)} words")
        if not self._dragging:
            self.words_table.set_words(self.words)
        self.b_undo.setEnabled(bool(self._undo))
        self.b_redo.setEnabled(bool(self._redo))
        self._sync_time()
        self.schedule_redraw()

    # ---- style
    def _style_changed(self, path: str):
        if path in RESEGMENT_PATHS or path.startswith("segmentation") or path.startswith("accent"):
            if path.startswith("segmentation") and self.manual:
                self.lbl_status.setText("Phrases were edited by hand. To re-split: ⋯ → Re-split phrases automatically.")
            self.resegment()
        self.renderer.set_style(self.style)
        self.quick.load(self.style)
        self.schedule_redraw()

    def _quick_changed(self, path: str):
        self.panel.load(self.style)
        if path.startswith("segmentation") and self.manual:
            self._push_undo()
            self.manual = False   # user explicitly changed words-per-phrase: re-split
            for w in self.words:
                w.new_phrase = False
        self._style_changed(path)

    def _on_drag(self, x, y):
        self.style.layout.pos_x, self.style.layout.pos_y = x, y
        self.panel.load(self.style)
        self.quick.load(self.style)
        self.renderer.set_style(self.style)
        self.schedule_redraw()

    def _format_changed(self, i):
        w, h = self.cb_format.itemData(i)
        self._set_canvas(w, h, self.fps)

    def _set_canvas(self, w, h, fps):
        self.canvas_w, self.canvas_h, self.fps = w, h, fps
        self.preview.aspect = w / h
        self.renderer.fps = fps
        self.quick.load(self.style)
        self.preview.update()
        self.schedule_redraw()

    def _bg_changed(self, i):
        if i == 0:
            self.preview.bg_mode = "gradient"
        elif i == 1:
            self.preview.bg_mode = "checker"
        elif i == 2:
            self.preview.bg_mode = "image"
            self._grab_bg()
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Background image", "", "Images (*.png *.jpg *.jpeg *.webp)")
            if path:
                self.preview.background = QImage(path)
                self.preview.bg_mode = "image"
            else:
                self.cb_bg.setCurrentIndex(0)
        self.preview.update()

    def _grab_bg(self):
        if not self.media_path:
            self.lbl_status.setText("Open a video file to use its frames as background")
            return
        t = max(0.0, self.t - self.media_offset)
        if self._bg_cache_t is not None and abs(self._bg_cache_t - t) < 0.02:
            return
        try:
            out = subprocess.run([ffmpeg_exe(), "-loglevel", "error", "-ss", f"{t:.3f}", "-i", self.media_path,
                                  "-frames:v", "1", "-vf", "scale=-2:960", "-f", "image2pipe", "-vcodec", "png", "-"],
                                 capture_output=True, timeout=10)
            img = QImage.fromData(out.stdout, "PNG")
            if not img.isNull():
                self.preview.background = img
                self.preview.bg_mode = "image"
                self._bg_cache_t = t
                self.preview.update()
        except Exception as e:  # noqa: BLE001
            self.lbl_status.setText(f"Could not grab frame: {e}")

    # ================================================================== editing (undoable)
    def _snapshot(self) -> str:
        return json.dumps({"w": json.loads(words_to_json(self.words)), "m": self.manual})

    def _restore(self, snap: str):
        d = json.loads(snap)
        self.words = words_from_json(json.dumps(d["w"]))
        self.manual = d["m"]
        self.resegment()

    def _push_undo(self):
        self._undo.append(self._snapshot())
        self._undo = self._undo[-200:]
        self._redo.clear()

    def undo(self):
        if self._undo:
            self._redo.append(self._snapshot())
            self._restore(self._undo.pop())

    def redo(self):
        if self._redo:
            self._undo.append(self._snapshot())
            self._restore(self._redo.pop())

    def _begin_edit(self):
        self._push_undo()
        if not self.manual:
            freeze(self.words, self.phrases)
            self.manual = True

    def _card_text(self, i, text):
        if i >= len(self.phrases):
            return
        p = self.phrases[i]
        if " ".join(w.text for w in p.words) == text.strip():
            return
        s, e = p.words[0].start, p.words[-1].end
        self._begin_edit()
        set_phrase_text(self.words, p, text)
        for w in self.words:   # the user checked this phrase
            if s - 1e-6 <= w.start <= e + 1e-6:
                w.prob = 1.0
        self.resegment()

    def _set_phrase_time(self, i, s, e, finished=True):
        if i >= len(self.phrases):
            return
        if not self._dragging:
            self._begin_edit()
        self._dragging = not finished
        p = self.phrases[i]
        os_, oe = p.words[0].start, p.words[-1].end
        prev_end = self.phrases[i - 1].words[-1].end if i > 0 else 0.0
        next_start = self.phrases[i + 1].words[0].start if i + 1 < len(self.phrases) else 1e9
        ns = os_ if s is None else max(prev_end, min(float(s), oe - 0.05))
        ne = oe if e is None else min(next_start, max(float(e), ns + 0.05))
        retime(p.words, os_, oe, ns, ne)
        self.resegment()

    def _split(self, i, n_first):
        p = self.phrases[i]
        if len(p.words) < 2:
            self.lbl_status.setText("Single-word phrase, nothing to split")
            return
        n_first = max(1, min(len(p.words) - 1, n_first))
        self._begin_edit()
        p.words[n_first].new_phrase = True
        self.resegment()
        self.cards.set_active(i + 1)

    def _join(self, i):
        if i + 1 >= len(self.phrases):
            return
        self._begin_edit()
        self.phrases[i + 1].words[0].new_phrase = False
        self.resegment()
        self.cards.set_active(i)

    def _delete_phrase(self, i):
        self._begin_edit()
        ids = {id(w) for w in self.phrases[i].words}
        nxt = self.phrases[i + 1].words[0] if i + 1 < len(self.phrases) else None
        self.words = [w for w in self.words if id(w) not in ids]
        if nxt is not None:
            nxt.new_phrase = True
        self.resegment()

    def _words_table_changed(self):
        # the table edits self.words in place (accent, new phrase, times, text)
        self.resegment()

    def auto_phrases(self):
        self._push_undo()
        self.manual = False
        for w in self.words:
            w.new_phrase = False
        self.resegment()

    def find_replace(self):
        f, ok = QInputDialog.getText(self, "Find & replace", "Find:")
        if not ok or not f:
            return
        r, ok = QInputDialog.getText(self, "Find & replace", f"Replace “{f}” with:")
        if not ok:
            return
        self._begin_edit()
        n = 0
        for w in self.words:
            if f in w.text:
                w.text = w.text.replace(f, r)
                n += 1
        self.resegment()
        self.lbl_status.setText(f"Replaced in {n} words")

    def next_to_check(self):
        flagged = [i for i, p in enumerate(self.phrases) if any(w.prob < 0.5 for w in p.words)]
        if not flagged:
            return
        i = next((i for i in flagged if self.phrases[i].start > self.t + 0.01), flagged[0])
        self.seek(self.phrases[i].start + 0.01)
        self.cards.focus_text(i)

    # ================================================================== resolve
    def connect_resolve(self):
        try:
            name = self.bridge.connect()
            info = self.bridge.timeline_info()
            self.b_resolve.setText(f"● {info['name']} · {info['width']}×{info['height']} · {info['fps']:g} fps")
            self.b_resolve.setToolTip(name)
            self.b_resolve.setStyleSheet(f"color:{theme.OK}")
            self._set_canvas(info["width"], info["height"], info["fps"])
            self.cb_format.blockSignals(True)
            self.cb_format.insertItem(0, f"Timeline · {info['width']}×{info['height']}", (info["width"], info["height"]))
            self.cb_format.setCurrentIndex(0)
            self.cb_format.blockSignals(False)
            return True
        except Exception as e:  # noqa: BLE001
            self.b_resolve.setStyleSheet(f"color:{theme.ERR}")
            QMessageBox.warning(self, "Resolve", str(e))
            return False

    def audio_from_timeline(self):
        if not self.bridge.connected and not self.connect_resolve():
            return
        out_dir = str(self._sub("Audio"))
        self._busy(True, "Resolve is rendering timeline audio…")
        try:
            from PySide6.QtWidgets import QApplication
            path = self.bridge.render_timeline_audio(
                out_dir, progress=lambda f, m: self._progress(f, m), pump=QApplication.processEvents)
        except Exception as e:  # noqa: BLE001
            self._busy(False, "")
            QMessageBox.warning(self, "Timeline audio", str(e))
            return
        self._busy(False, f"Audio ready: {os.path.basename(path)}")
        self.media_offset = 0.0
        self.rec.offset.setValue(0.0)
        self._set_media(path)
        self.recognize()

    # ================================================================== media / recognition
    def open_media(self):
        path, _ = QFileDialog.getOpenFileName(self, "Video or audio", "",
                                              "Media (*.mp4 *.mov *.m4v *.mkv *.wav *.mp3 *.m4a *.aac *.flac)")
        if not path:
            return
        self._set_media(path)
        self.lbl_status.setText(f"File: {os.path.basename(path)}. Click “Transcribe”.")
        if self.cb_bg.currentIndex() == 2:
            self._grab_bg()

    def recognize(self):
        if not self.media_path:
            QMessageBox.information(self, "Transcription", "Click “＋ Source” first.")
            return
        engine = self.rec.engine.currentText()
        if engine.startswith("("):
            QMessageBox.warning(self, "Transcription", "Whisper is not installed. Run install.command again.")
            return
        self.media_offset = self.rec.offset.value()
        self._run(tr.transcribe, self._recognized, "Transcribing…", self.media_path,
                  model=self.rec.model.currentText(), language=self.rec.lang.currentData(),
                  engine=engine, offset=self.media_offset, initial_prompt=self.rec.prompt.text())

    def _recognized(self, words):
        if not words:
            QMessageBox.information(self, "Transcription", "No speech found.")
            return
        self._push_undo()
        self.words = words
        self.manual = False
        self.timeline.zoom_fit()
        self.resegment()
        self.seek(words[0].start)
        self.lbl_status.setText(f"Transcribed {len(words)} words, {len(self.phrases)} phrases")

    # ================================================================== export
    def _sub(self, name: str) -> Path:
        """Output folder layout: <out>/Renders, <out>/SRT, <out>/Projects, <out>/Audio"""
        p = Path(self.out_dir) / (hub.FOLDERS[name] if self.hub_folder else name)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _show_out_dir(self):
        self.b_outdir.setText(f"📁 {self.out_dir}")
        self.b_outdir.setToolTip("Click to choose another folder")

    def choose_out_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Where to save renders", self.out_dir)
        if d:
            self.out_dir, self.hub_folder = d, None
            self.settings.setValue("out_dir", d)
            self._show_out_dir()
            self.lbl_status.setText(f"Renders will be saved to: {d}")

    def export_srt(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save SRT", str(self._sub("SRT") / "subtitles.srt"),
                                              "SRT (*.srt)")
        if path:
            export_srt(self.phrases, path)
            self.lbl_status.setText(f"SRT saved: {path}")

    def render_mov(self, insert: bool):
        if not self.phrases:
            return
        if insert and not self.bridge.connected and not self.connect_resolve():
            return
        if insert:
            info = self.bridge.timeline_info()
            self._set_canvas(info["width"], info["height"], info["fps"])
            stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            path = str(self._sub("Renders") / f"{info['name']}_subs_{stamp}.mov".replace("/", "_"))
        else:
            path, _ = QFileDialog.getSaveFileName(self, "Save overlay", str(self._sub("Renders") / "subtitles.mov"),
                                                  "ProRes 4444 (*.mov)")
            if not path:
                return
        t0 = max(0.0, self.phrases[0].start - 0.05)
        t0 = int(t0 * self.fps) / self.fps
        t1 = self.phrases[-1].end + 0.05
        r = Renderer(self.style.clone(), self.phrases, self.canvas_w, self.canvas_h, self.fps)

        def job(progress, cancelled):
            n = render_overlay(r, t0, t1, path, progress=progress, cancelled=cancelled)
            return (path, n, t0)

        def finished(res):
            p, n, start = res
            msg = f"Done: {p}"
            if insert:
                try:
                    msg = self.bridge.insert_overlay(p, start, n) + f" · {os.path.basename(p)}"
                except Exception as e:  # noqa: BLE001
                    QMessageBox.warning(self, "Resolve", f"Rendered, but not inserted:\n{e}\n\n{p}")
                    return
            self.lbl_status.setText(msg)

        self._run(job, finished, "Rendering subtitle overlay…", pass_through=True)

    # ================================================================== worker plumbing
    def _run(self, fn, on_done, msg, *a, pass_through=False, **kw):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Busy", "Wait for the current task to finish.")
            return
        if pass_through:
            w = Worker(lambda progress, cancelled: fn(progress, cancelled))
        else:
            w = Worker(fn, *a, **kw)
        w.progress.connect(self._progress)
        w.done.connect(lambda res: (self._busy(False, ""), on_done(res)))
        w.failed.connect(lambda err: (self._busy(False, "Error"), QMessageBox.warning(self, "Error", err)))
        self.worker = w
        self._busy(True, msg)
        w.start()

    def _progress(self, f, m):
        self.progress.setValue(int(f * 1000))
        if m:
            self.lbl_status.setText(m)

    def _busy(self, on, msg):
        self.b_cancel.setEnabled(on)
        self.b_recognize.setEnabled(not on)
        self.b_insert.setEnabled(not on)
        if not on:
            self.progress.setValue(0)
        if msg:
            self.lbl_status.setText(msg)

    def _cancel(self):
        if self.worker:
            self.worker.cancel = True

    # ================================================================== presets
    def _load_builtin_first(self) -> Style:
        files = sorted(BUILTIN_PRESETS.glob("*.json"))
        if files:
            try:
                return Style.from_json(files[0].read_text(encoding="utf-8"))
            except Exception:
                pass
        return Style()

    def _preset_items(self):
        items = []
        for f in sorted(BUILTIN_PRESETS.glob("*.json")):
            items.append((str(f), Style.from_json(f.read_text(encoding="utf-8")), False))
        for f in sorted((user_dir() / "presets").glob("*.json")):
            try:
                items.append((str(f), Style.from_json(f.read_text(encoding="utf-8")), True))
            except Exception:
                pass
        return items

    def refresh_presets(self, select: str | None = None):
        items = self._preset_items()
        if select is None and self.preset_key is None and items:
            select = items[0][0]
        self.preset_key = select or self.preset_key
        self.gallery.set_presets(items, self.preset_key)

    def _apply_style(self, st: Style):
        self.style = st
        self.panel.load(st)
        self.quick.load(st)
        self.renderer.set_style(st)
        self.resegment()

    def _preset_picked(self, key):
        self.preset_key = key
        st = Style.from_json(Path(key).read_text(encoding="utf-8"))
        st.layout.pos_x, st.layout.pos_y = self.style.layout.pos_x, self.style.layout.pos_y
        self._apply_style(st)

    def save_preset(self):
        name, ok = QInputDialog.getText(self, "Save preset", "Name:", text=self.style.name)
        if not ok or not name.strip():
            return
        self.style.name = name.strip()
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in self.style.name).strip()
        path = user_dir() / "presets" / f"{safe}.json"
        path.write_text(self.style.to_json(), encoding="utf-8")
        self.refresh_presets(str(path))
        self.lbl_status.setText(f"Preset saved: {self.style.name}")

    def delete_preset(self):
        f = self.preset_key
        if not f or Path(f).parent == BUILTIN_PRESETS:
            QMessageBox.information(self, "Presets", "Built-in presets can’t be deleted. Pick one of your presets in the gallery.")
            return
        Path(f).unlink(missing_ok=True)
        self.preset_key = None
        self.refresh_presets()

    def import_preset(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import preset", "", "JSON (*.json)")
        if path:
            st = Style.from_json(Path(path).read_text(encoding="utf-8"))
            dst = user_dir() / "presets" / Path(path).name
            dst.write_text(st.to_json(), encoding="utf-8")
            self.refresh_presets(str(dst))
            self._apply_style(st)

    def export_preset(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export preset", f"{self.style.name}.json", "JSON (*.json)")
        if path:
            Path(path).write_text(self.style.to_json(), encoding="utf-8")

    # ================================================================== project
    def save_project(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project", str(self._sub("Projects") / "subtitles.kinecaps"),
                                              "KineCaps (*.kinecaps)")
        if not path:
            return
        data = {"version": 2, "style": self.style.to_dict(), "words": json.loads(words_to_json(self.words)),
                "manual": self.manual, "media_path": self.media_path, "media_offset": self.media_offset,
                "canvas": [self.canvas_w, self.canvas_h, self.fps]}
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        self.lbl_status.setText(f"Project saved: {path}")

    def open_from_hub(self, path: str):
        """Continue with a project sent by Resolve Motion: its words, folder, frame size and client."""
        try:
            d = hub.load(path)
        except (OSError, ValueError, KeyError, TypeError) as e:
            QMessageBox.warning(self, "Resolve Motion", f"Could not open the project:\n{e}")
            return
        self.setWindowState((self.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        self.raise_()
        self.activateWindow()
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Busy", "Wait for the current task to finish, then open the project again.")
            return
        same = self.hub_folder == d["folder"]
        if self._undo and QMessageBox.question(
                self, "Resolve Motion", f"Open “{d['project']}” from Motion?\nThe words in this window are replaced (Undo brings them back)."
                ) != QMessageBox.Yes:
            return
        self._push_undo()
        self.words, self.manual = d["words"], False
        self.out_dir = self.hub_folder = d["folder"]  # for this window only, the saved folder stays as it was
        self._show_out_dir()
        self.media_offset = 0.0
        self.rec.offset.setValue(0.0)
        if d.get("media") and os.path.exists(d["media"]):
            self._set_media(d["media"])
            self._bg_cache_t = None
            self.cb_bg.setCurrentIndex(2)
        w, h, fps = d["canvas"]
        self._set_canvas(int(w), int(h), float(fps))
        if same:
            self.resegment()  # keep the style the user has been working on
        else:
            self._apply_style(hub.dress(self.style, d.get("client")))
        self.timeline.zoom_fit()
        if self.words:
            self.seek(self.words[0].start)
        self.setWindowTitle(f"{d['project']} · KineCaps")
        self.lbl_status.setText(f"Opened from Motion: {d['project']}")

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open project", str(self._sub("Projects")), "KineCaps (*.kinecaps)")
        if not path:
            return
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        self._push_undo()
        self.words = words_from_json(json.dumps(d.get("words", [])))
        self.manual = bool(d.get("manual", False))
        self.media_offset = float(d.get("media_offset", 0))
        self.rec.offset.setValue(self.media_offset)
        mp = d.get("media_path")
        if mp and os.path.exists(mp):
            self._set_media(mp)
        w, h, fps = d.get("canvas", [1080, 1920, 30])
        self._set_canvas(w, h, fps)
        self._apply_style(Style.from_dict(d.get("style", {})))
