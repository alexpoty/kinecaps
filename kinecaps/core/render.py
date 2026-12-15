"""Frame renderer: (style, phrases, time) -> transparent RGBA QImage.

The same code draws the live preview and the final overlay clip, so what you
see in the window is exactly what lands on the Resolve timeline.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen, QTransform)

from .easing import clamp, ease
from .model import Fill, Phrase, Style

# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def make_font(family: str, px: float, weight: int, italic: bool, tracking: float) -> QFont:
    f = QFont(family)
    f.setPixelSize(max(1, int(round(px))))
    try:
        f.setWeight(QFont.Weight(int(weight)))
    except Exception:  # pragma: no cover
        f.setBold(weight >= 600)
    try:  # variable fonts (Qt >= 6.7)
        f.setVariableAxis(QFont.Tag("wght"), float(weight))
    except Exception:
        pass
    f.setItalic(italic)
    if tracking:
        f.setLetterSpacing(QFont.PercentageSpacing, 100.0 + tracking)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def qcolor(hexstr: str, alpha: float = 1.0) -> QColor:
    c = QColor(hexstr)
    c.setAlphaF(clamp(alpha) * c.alphaF())
    return c


def fill_brush(fill: Fill, rect: QRectF, alpha: float = 1.0) -> QBrush:
    if fill.mode == "gradient":
        a = math.radians(fill.angle)
        cx, cy = rect.center().x(), rect.center().y()
        dx = math.cos(a) * rect.width() / 2
        dy = math.sin(a) * rect.height() / 2
        g = QLinearGradient(QPointF(cx - dx, cy - dy), QPointF(cx + dx, cy + dy))
        g.setColorAt(0.0, qcolor(fill.color, alpha))
        g.setColorAt(1.0, qcolor(fill.color2, alpha))
        return QBrush(g)
    return QBrush(qcolor(fill.color, alpha))


def _qimage_to_array(img: QImage) -> np.ndarray:
    w, h = img.width(), img.height()
    ptr = img.constBits()
    arr = np.frombuffer(ptr, dtype=np.uint8, count=img.sizeInBytes()).reshape(h, img.bytesPerLine())
    return arr[:, : w * 4].reshape(h, w, 4)


def _box_blur_axis(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    if r < 1:
        return a
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    p = np.pad(a, pad, mode="constant")
    c = np.cumsum(p, axis=axis, dtype=np.float32)
    n = a.shape[axis]
    hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
    lo = np.take(c, np.arange(0, n), axis=axis)
    return (hi - lo) / (2 * r + 1)


def _blur_fixed(img: QImage, f: float, r: int) -> QImage:
    """Downscale by (fractional) factor f, 3 box passes of radius r, upscale back."""
    w, h = img.width(), img.height()
    sw, sh = max(1, int(round(w / f))), max(1, int(round(h / f)))
    small = img.scaled(sw, sh, Qt.IgnoreAspectRatio, Qt.SmoothTransformation) if f > 1.001 else img
    small = small.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    a = _qimage_to_array(small).astype(np.float32)
    for _ in range(3):
        a = _box_blur_axis(a, r, 0)
        a = _box_blur_axis(a, r, 1)
    out = np.ascontiguousarray(np.clip(a + 0.5, 0, 255).astype(np.uint8))
    res = QImage(out.data, sw, sh, sw * 4, QImage.Format_ARGB32_Premultiplied).copy()
    if (sw, sh) != (w, h):
        res = res.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return res


_SIG_R1 = 1.414   # sigma of 3 box passes, radius 1
_SIG_R2 = 2.449   # sigma of 3 box passes, radius 2


def blur_image(img: QImage, sigma: float) -> QImage:
    """Approximate gaussian blur that changes *continuously* with sigma (no steps while animating)."""
    if sigma < 0.25 or img.isNull():
        return img
    if sigma < _SIG_R1:  # cross-fade between sharp and the smallest blur
        b = _blur_fixed(img, 1.0, 1)
        k = sigma / _SIG_R1
        src = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)  # keep alive while reading
        a0 = _qimage_to_array(src).astype(np.float32)
        a1 = _qimage_to_array(b).astype(np.float32)
        out = np.ascontiguousarray(np.clip(a0 + (a1 - a0) * k + 0.5, 0, 255).astype(np.uint8))
        w, h = img.width(), img.height()
        return QImage(out.data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()
    if sigma < _SIG_R2:
        return _blur_fixed(img, sigma / _SIG_R1, 1)
    return _blur_fixed(img, sigma / _SIG_R2, 2)


def tint(img: QImage, color: QColor) -> QImage:
    out = img.copy()
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(out.rect(), color)
    p.end()
    return out


# --------------------------------------------------------------------------
# layout
# --------------------------------------------------------------------------
@dataclass
class WordBox:
    text: str
    font: QFont
    accent: bool
    width: float
    ascent: float
    descent: float
    x: float = 0.0       # left of glyph run, frame coords
    y: float = 0.0       # baseline, frame coords
    path: QPainterPath | None = None
    size: float = 0.0    # font px

    @property
    def rect(self) -> QRectF:
        return QRectF(self.x, self.y - self.ascent, self.width, self.ascent + self.descent)


@dataclass
class WordState:
    visible: bool
    opacity: float = 1.0
    scale: float = 1.0
    dx: float = 0.0
    dy: float = 0.0
    rot: float = 0.0
    blur: float = 0.0
    chars: int = -1      # typewriter: number of visible chars (-1 = all)
    active: float = 0.0  # 0..1 highlight amount
    wipe: float = -1.0   # accent wipe progress (-1 = none)
    spoken: bool = True

    def key(self):
        return (self.visible, round(self.opacity, 3), round(self.scale, 3), round(self.dx, 1),
                round(self.dy, 1), round(self.rot, 1), round(self.blur, 1), self.chars,
                round(self.active, 3), round(self.wipe, 3), self.spoken)


class Renderer:
    def __init__(self, style: Style, phrases: list[Phrase], width: int, height: int, fps: float = 30.0):
        self.style = style
        self.width = width
        self.height = height
        self.fps = fps
        self._layouts: dict[int, list[WordBox]] = {}
        self.set_phrases(phrases)

    # ---- configuration ---------------------------------------------------
    def set_phrases(self, phrases: list[Phrase]):
        self.phrases = sorted(phrases, key=lambda p: p.start)
        self._starts = [p.start for p in self.phrases]
        self._max_len = max((p.end - p.start for p in self.phrases), default=0.0)
        self._layouts.clear()

    def set_style(self, style: Style):
        self.style = style
        self._layouts.clear()

    def set_size(self, width: int, height: int):
        self.width, self.height = width, height
        self._layouts.clear()

    # ---- layout ----------------------------------------------------------
    def _word_font(self, accent: bool, scale: float = 1.0) -> tuple[QFont, float]:
        st, ts, ac = self.style, self.style.text, self.style.accent
        base_px = ts.size * self.height * scale
        if accent:
            px = base_px * ac.size_mult
            return make_font(ac.font, px, ac.weight, ac.italic, ts.tracking), px
        return make_font(ts.font, base_px, ts.weight, ts.italic, ts.tracking), base_px

    def layout(self, phrase: Phrase) -> list[WordBox]:
        key = id(phrase)
        if key in self._layouts:
            return self._layouts[key]
        st = self.style
        L = st.layout
        boxes: list[WordBox] = []
        accents = phrase.accents or [False] * len(phrase.words)
        displays = phrase.display or [w.text for w in phrase.words]
        max_w = L.max_width * self.width
        for text, acc in zip(displays, accents):
            font, px = self._word_font(acc)
            fm = QFontMetricsF(font)
            width = fm.horizontalAdvance(text)
            if width > max_w and width > 0:  # shrink a single over-wide word to fit
                font, px = self._word_font(acc, scale=max_w / width * 0.98)
                fm = QFontMetricsF(font)
                width = fm.horizontalAdvance(text)
            wb = WordBox(text=text, font=font, accent=acc, width=width,
                         ascent=fm.ascent() * 0.78, descent=fm.descent() * 0.6, size=px)
            path = QPainterPath()
            path.setFillRule(Qt.WindingFill)
            path.addText(0, 0, font, text)
            wb.path = path
            boxes.append(wb)

        base_px = st.text.size * self.height
        space = L.word_spacing * base_px
        if st.active.enabled:  # room for the highlighted word to grow / its box
            space += max(0.0, st.active.scale - 1.0) * base_px * 2.2
            if st.active.box_enabled:
                space += st.active.box_padding * base_px * 2

        # group into hard blocks (accent on its own line)
        blocks: list[list[int]] = []
        cur: list[int] = []
        for i, b in enumerate(boxes):
            if b.accent and st.accent.own_line:
                if cur:
                    blocks.append(cur)
                blocks.append([i])
                cur = []
            else:
                cur.append(i)
        if cur:
            blocks.append(cur)

        lines: list[list[int]] = []
        for blk in blocks:
            line: list[int] = []
            lw = 0.0
            for i in blk:
                w = boxes[i].width
                if line and lw + space + w > max_w:
                    lines.append(line)
                    line, lw = [], 0.0
                lw = lw + (space if line else 0) + w
                line.append(i)
            if line:
                lines.append(line)

        # merge overflowing lines (respect max_lines by joining the shortest tail)
        while len(lines) > max(1, L.max_lines) and len(lines) > 1:
            # merge two adjacent lines with the smallest combined width (only if it still fits)
            best, bi = None, -1
            for k in range(len(lines) - 1):
                ids = lines[k] + lines[k + 1]
                if st.accent.own_line and any(boxes[i].accent for i in ids):
                    continue
                cw = sum(boxes[i].width for i in ids) + space * (len(ids) - 1)
                if cw <= max_w and (best is None or cw < best):
                    best, bi = cw, k
            if bi < 0:
                break
            lines[bi] = lines[bi] + lines[bi + 1]
            del lines[bi + 1]

        # vertical metrics
        line_h = []
        for ln in lines:
            a = max(boxes[i].ascent for i in ln)
            d = max(boxes[i].descent for i in ln)
            line_h.append((a, d))
        gap = base_px * 0.12 * L.line_spacing + (L.line_spacing - 1.0) * base_px
        total_h = sum(a + d for a, d in line_h) + gap * (len(lines) - 1)
        cx, cy = L.pos_x * self.width, L.pos_y * self.height
        y = cy - total_h / 2
        for ln, (a, d) in zip(lines, line_h):
            lw = sum(boxes[i].width for i in ln) + space * (len(ln) - 1)
            if L.align == "left":
                x = cx - max_w / 2
            elif L.align == "right":
                x = cx + max_w / 2 - lw
            else:
                x = cx - lw / 2
            base = y + a
            for i in ln:
                boxes[i].x = x
                boxes[i].y = base
                x += boxes[i].width + space
            y += a + d + gap
        self._layouts[key] = boxes
        return boxes

    # ---- animation state ---------------------------------------------------
    def word_state(self, phrase: Phrase, i: int, t: float) -> WordState:
        st = self.style
        an, ac, act = st.anim, st.accent, st.active
        w = phrase.words[i]
        box = self.layout(phrase)[i]
        fs = box.size
        is_acc = box.accent

        t_in = w.start if act.reveal_words else phrase.start + i * an.stagger
        if t < phrase.start or t >= phrase.end:
            return WordState(False)
        if act.reveal_words and t < w.start and an.in_type == "none":
            return WordState(False)
        if t < t_in:
            return WordState(False)

        s = WordState(True)
        dur = max(1e-4, an.in_duration)
        p = clamp((t - t_in) / dur)
        e = ease(an.in_ease, p)
        dist = an.slide_distance * fs
        typ = an.in_type
        if typ == "fade":
            s.opacity = e
        elif typ == "pop":
            s.scale = 0.55 + 0.45 * e
            s.opacity = clamp(p * 2.5)
        elif typ == "bounce":
            s.scale = 0.35 + 0.65 * e
            s.dy = (1 - e) * dist
            s.opacity = clamp(p * 4)
        elif typ == "slide_up":
            s.dy = (1 - e) * dist
            s.opacity = clamp(e)
        elif typ == "slide_down":
            s.dy = -(1 - e) * dist
            s.opacity = clamp(e)
        elif typ == "zoom_in":
            s.scale = 1 + (1 - e) * 1.6
            s.opacity = clamp(e)
        elif typ == "blur_in":
            s.blur = (1 - e) * an.blur_amount * fs
            s.scale = 1 + (1 - e) * 0.18
            s.opacity = clamp(p * 2)
        elif typ == "typewriter":
            n = len(box.text)
            s.chars = min(n, int(math.ceil(p * n)))
        elif typ == "drop":
            s.dy = -(1 - e) * dist * 2
            s.rot = (1 - e) * -22
            s.opacity = clamp(p * 3)

        if is_acc and ac.punch_scale > 1.0:
            bp = clamp((t - t_in) / (dur * 1.8))
            s.scale *= 1 + (ac.punch_scale - 1) * math.sin(math.pi * bp)

        # out animation (inside phrase end)
        od = max(1e-4, an.out_duration)
        if an.out_type != "none":
            po = clamp((t - (phrase.end - od)) / od)
            if po > 0:
                o = ease(an.out_ease, po)
                ot = an.out_type
                if ot == "fade":
                    s.opacity *= 1 - o
                elif ot == "pop_out":
                    s.scale *= max(0.0, 1 - o)
                elif ot == "slide_up":
                    s.dy -= o * dist
                    s.opacity *= 1 - o
                elif ot == "slide_down":
                    s.dy += o * dist
                    s.opacity *= 1 - o
                elif ot == "blur_out":
                    s.blur += o * an.blur_amount * fs
                    s.opacity *= 1 - o
                elif ot == "zoom_out":
                    s.scale *= 1 - 0.5 * o
                    s.opacity *= 1 - o

        # active word highlight
        s.spoken = t >= w.start
        if act.enabled:
            nxt_start = phrase.words[i + 1].start if i + 1 < len(phrase.words) else phrase.end
            w_end = max(w.end, nxt_start)
            tr = max(1e-3, act.transition)
            a = clamp((t - w.start) / tr + 1.0) * clamp((w_end - t) / tr)
            s.active = a
            s.scale *= 1 + (act.scale - 1) * a
        if not s.spoken:
            s.opacity *= act.upcoming_opacity

        if is_acc and ac.wipe:
            s.wipe = clamp((t - max(t_in, w.start)) / max(1e-3, ac.wipe_duration))
        return s

    # ---- frame ---------------------------------------------------------------
    def visible_phrases(self, t: float) -> list[Phrase]:
        hi = bisect.bisect_right(self._starts, t)
        lo = bisect.bisect_left(self._starts, t - self._max_len - 1e-6)
        return [p for p in self.phrases[lo:hi] if p.start <= t < p.end]

    def frame_key(self, t: float):
        parts = []
        for p in self.visible_phrases(t):
            parts.append((id(p), tuple(self.word_state(p, i, t).key() for i in range(len(p.words)))))
        return tuple(parts)

    def render(self, t: float, background: QImage | None = None) -> QImage:
        img = QImage(self.width, self.height, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        if background is not None:
            p = QPainter(img)
            p.drawImage(img.rect(), background)
            p.end()
        for ph in self.visible_phrases(t):
            self._render_phrase(img, ph, t)
        return img

    def _word_transform(self, box: WordBox, s: WordState) -> QTransform:
        c = box.rect.center()
        tr = QTransform()
        tr.translate(c.x() + s.dx, c.y() + s.dy)
        if s.rot:
            tr.rotate(s.rot)
        tr.scale(s.scale, s.scale)
        tr.translate(-c.x(), -c.y())
        return tr

    def _render_phrase(self, img: QImage, ph: Phrase, t: float):
        st = self.style
        ts, ac, act = st.text, st.accent, st.active
        boxes = self.layout(ph)
        states = [self.word_state(ph, i, t) for i in range(len(boxes))]
        vis = [(b, s) for b, s in zip(boxes, states) if s.visible and s.opacity > 0.003 and s.scale > 0.003]
        if not vis:
            return
        base_px = ts.size * self.height

        # bounding rect of the whole phrase
        union = QRectF()
        for b, s in vis:
            union = union.united(self._word_transform(b, s).mapRect(b.rect))
        pad = base_px * (1.5 + ts.glow_radius * 3 + ts.shadow_blur * 3 + st.anim.blur_amount * 2) \
            + abs(ts.shadow_dx * base_px) + abs(ts.shadow_dy * base_px)
        crop = union.adjusted(-pad, -pad, pad, pad).toAlignedRect().intersected(img.rect())
        if crop.isEmpty():
            return

        painter = QPainter(img)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

        # phrase background box
        if st.box.enabled:
            op = max(s.opacity for _, s in vis)
            r = QRectF()
            for b, s in vis:
                r = r.united(self._word_transform(b, s).mapRect(b.rect))
            r = r.adjusted(-st.box.padding_x * base_px, -st.box.padding_y * base_px,
                           st.box.padding_x * base_px, st.box.padding_y * base_px)
            painter.setPen(Qt.NoPen)
            painter.setBrush(qcolor(st.box.color, st.box.opacity * op))
            rad = st.box.radius * base_px
            painter.drawRoundedRect(r, rad, rad)

        # active-word box
        if act.enabled and act.box_enabled:
            for b, s in vis:
                if s.active <= 0.001:
                    continue
                tr = self._word_transform(b, s)
                padv = act.box_padding * b.size
                r = tr.mapRect(b.rect.adjusted(-padv, -padv * 0.6, padv, padv * 0.6))
                painter.setPen(Qt.NoPen)
                painter.setBrush(qcolor(act.box_color, act.box_opacity * s.active * s.opacity))
                rad = act.box_radius * b.size
                painter.drawRoundedRect(r, rad, rad)

        # text layer (cropped)
        layer = QImage(crop.size(), QImage.Format_ARGB32_Premultiplied)
        layer.fill(Qt.transparent)
        lp = QPainter(layer)
        lp.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        lp.translate(-crop.x(), -crop.y())
        for b, s in vis:
            samples = [(s, 1.0)]
            if st.anim.motion_blur:
                s_prev = self.word_state(ph, boxes.index(b), t - 0.5 / max(1.0, self.fps))
                if s_prev.visible and (abs(s_prev.dy - s.dy) > 1 or abs(s_prev.scale - s.scale) > 0.01):
                    n = 5
                    samples = [(_lerp_state(s_prev, s, k / (n - 1)), 1.0 / n * 1.6) for k in range(n)]
            for ss, w_op in samples:
                if ss.blur > 0.6:
                    self._draw_word_blurred(lp, b, ss, t, crop, w_op)
                else:
                    self._draw_word(lp, b, ss, w_op)
        lp.end()

        # shadow & glow beneath text
        if ts.shadow and ts.shadow_opacity > 0:
            sh = blur_image(tint(layer, qcolor(ts.shadow_color)), ts.shadow_blur * base_px * 0.5)
            painter.setOpacity(ts.shadow_opacity)
            painter.drawImage(QPointF(crop.x() + ts.shadow_dx * base_px, crop.y() + ts.shadow_dy * base_px), sh)
            painter.setOpacity(1.0)
        if ts.glow and ts.glow_strength > 0:
            gl = blur_image(tint(layer, qcolor(ts.glow_color)), ts.glow_radius * base_px * 0.5)
            strength = ts.glow_strength
            painter.setCompositionMode(QPainter.CompositionMode_Plus)
            while strength > 0.001:
                painter.setOpacity(min(1.0, strength))
                painter.drawImage(crop.topLeft(), gl)
                strength -= 1.0
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            painter.setOpacity(1.0)
        painter.drawImage(crop.topLeft(), layer)
        painter.end()

    def _word_path(self, b: WordBox, s: WordState) -> QPainterPath:
        if s.chars >= 0 and s.chars < len(b.text):
            path = QPainterPath()
            path.setFillRule(Qt.WindingFill)
            path.addText(0, 0, b.font, b.text[: s.chars])
            return path
        return b.path

    def _draw_word(self, p: QPainter, b: WordBox, s: WordState, op_mult: float = 1.0):
        st = self.style
        ts, ac, act = st.text, st.accent, st.active
        path0 = self._word_path(b, s)
        if path0.isEmpty():
            return
        tr = QTransform().translate(b.x, b.y) * self._word_transform(b, s)
        path = tr.map(path0)
        rect = path.boundingRect()
        op = s.opacity * op_mult
        p.save()
        p.setOpacity(clamp(op))
        if ts.stroke_width > 0:
            pen = QPen(qcolor(ts.stroke_color), ts.stroke_width * b.size * 2 * s.scale)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.setPen(Qt.NoPen)
        fill = ac.fill if b.accent else ts.fill
        p.fillPath(path, fill_brush(fill, rect))
        if act.enabled and act.color_enabled and s.active > 0.001 and not b.accent:
            p.setOpacity(clamp(op * s.active))
            p.fillPath(path, QBrush(qcolor(act.color)))
            p.setOpacity(clamp(op))
        if b.accent and 0.0 <= s.wipe < 1.0:
            bw = rect.width() * 0.45
            cx = rect.left() - bw + (rect.width() + 2 * bw) * s.wipe
            g = QLinearGradient(QPointF(cx - bw, 0), QPointF(cx + bw, 0))
            g.setColorAt(0.0, qcolor(ac.wipe_color, 0))
            g.setColorAt(0.5, qcolor(ac.wipe_color, 1))
            g.setColorAt(1.0, qcolor(ac.wipe_color, 0))
            p.fillPath(path, QBrush(g))
        p.restore()

    def _draw_word_blurred(self, p: QPainter, b: WordBox, s: WordState, t: float, crop, op_mult: float):
        tmp = QImage(crop.size(), QImage.Format_ARGB32_Premultiplied)
        tmp.fill(Qt.transparent)
        tp = QPainter(tmp)
        tp.setRenderHints(QPainter.Antialiasing)
        tp.translate(-crop.x(), -crop.y())
        s2 = WordState(**{**s.__dict__, "blur": 0.0})
        self._draw_word(tp, b, s2, op_mult)
        tp.end()
        p.save()
        p.resetTransform()
        p.drawImage(0, 0, blur_image(tmp, s.blur * 0.5))
        p.restore()


def _lerp_state(a: WordState, b: WordState, k: float) -> WordState:
    def L(x, y):
        return x + (y - x) * k
    return WordState(True, L(a.opacity, b.opacity), L(a.scale, b.scale), L(a.dx, b.dx), L(a.dy, b.dy),
                     L(a.rot, b.rot), L(a.blur, b.blur), b.chars, L(a.active, b.active), b.wipe, b.spoken)
