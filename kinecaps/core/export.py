"""Render the subtitle overlay to a ProRes 4444 (with alpha) .mov and export SRT."""
from __future__ import annotations

import math
import shutil
import subprocess
from typing import Callable

from PySide6.QtGui import QImage

from .model import Phrase
from .render import Renderer


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
    raise RuntimeError("ffmpeg not found (pip install imageio-ffmpeg)")


def fps_rational(fps: float) -> str:
    for nom in (24, 30, 48, 60, 120):
        if abs(fps - nom * 1000 / 1001) < 0.01:
            return f"{nom * 1000}/1001"
    if abs(fps - round(fps)) < 1e-3:
        return str(int(round(fps)))
    return f"{fps:.6f}"


def render_overlay(renderer: Renderer, t_start: float, t_end: float, out_path: str,
                   progress: Callable[[float, str], None] | None = None,
                   cancelled: Callable[[], bool] | None = None) -> int:
    """Encode frames [t_start, t_end) to out_path. Returns number of frames written."""
    fps = renderer.fps
    f0 = int(math.floor(t_start * fps + 1e-6))
    f1 = int(math.ceil(t_end * fps - 1e-6))
    n = max(1, f1 - f0)
    w, h = renderer.width, renderer.height
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}", "-r", fps_rational(fps), "-i", "-",
           "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le",
           "-alpha_bits", "16", "-vendor", "apl0", "-r", fps_rational(fps), out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    last_key = object()
    last_bytes = b""
    blank = None
    try:
        for k in range(n):
            if cancelled and cancelled():
                raise RuntimeError("Cancelled")
            t = (f0 + k) / fps
            key = renderer.frame_key(t)
            if key != last_key:
                if not key:
                    if blank is None:
                        blank = bytes(w * h * 4)
                    last_bytes = blank
                else:
                    img = renderer.render(t).convertToFormat(QImage.Format_ARGB32)
                    last_bytes = bytes(img.constBits())[: w * h * 4] if img.bytesPerLine() == w * 4 \
                        else b"".join(bytes(img.constScanLine(y))[: w * 4] for y in range(h))
                last_key = key
            proc.stdin.write(last_bytes)
            if progress and (k % 10 == 0 or k == n - 1):
                progress((k + 1) / n, f"Frame {k + 1} of {n}")
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="ignore")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg: " + err[-800:])
    except BaseException:
        proc.kill()
        raise
    return n


def _srt_time(t: float) -> str:
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def export_srt(phrases: list[Phrase], path: str) -> None:
    lines = []
    for i, p in enumerate(phrases, 1):
        text = " ".join(p.display or [w.text for w in p.words])
        lines += [str(i), f"{_srt_time(p.start)} --> {_srt_time(p.end)}", text, ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
