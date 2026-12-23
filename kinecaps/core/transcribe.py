"""Speech -> word-level timestamps using Whisper (local, offline after first model download).

Engines:
  * faster-whisper  (default, CPU/NVIDIA, works everywhere)
  * mlx-whisper     (Apple Silicon GPU, much faster on M1..M4 Macs; optional)
"""
from __future__ import annotations

import os
import platform
import subprocess
from typing import Callable

import numpy as np

from .model import Word

MODELS = ["large-v3-turbo", "large-v3", "medium", "small", "base"]
LANGS = [("auto", "Auto"), ("ru", "Russian"), ("uk", "Ukrainian"), ("en", "English")]

MLX_REPOS = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "base": "mlx-community/whisper-base-mlx",
}


def available_engines() -> list[str]:
    eng = []
    try:
        import mlx_whisper  # noqa: F401
        eng.append("mlx-whisper")
    except Exception:
        pass
    try:
        import faster_whisper  # noqa: F401
        eng.append("faster-whisper")
    except Exception:
        pass
    return eng


def default_engine() -> str | None:
    eng = available_engines()
    if "mlx-whisper" in eng and platform.machine() == "arm64":
        return "mlx-whisper"
    return eng[0] if eng else None


def _ffmpeg() -> str:
    from .export import ffmpeg_exe
    return ffmpeg_exe()


def ensure_ffmpeg_on_path() -> None:
    """Some libraries call plain `ffmpeg`; apps launched from Resolve/Finder have no Homebrew PATH.
    Expose the bundled imageio-ffmpeg binary under the name `ffmpeg`."""
    try:
        exe = _ffmpeg()
    except Exception:
        return
    d = os.path.join(os.path.expanduser("~"), ".kinecaps", "bin")
    link = os.path.join(d, "ffmpeg")
    try:
        os.makedirs(d, exist_ok=True)
        if os.path.realpath(link) != os.path.realpath(exe):
            if os.path.lexists(link):
                os.remove(link)
            os.symlink(exe, link)
    except OSError:
        return
    if d not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


def load_audio(path: str, sr: int = 16000) -> np.ndarray:
    """Decode any audio/video file to mono float32 at `sr` using the bundled ffmpeg."""
    out = subprocess.run([_ffmpeg(), "-nostdin", "-loglevel", "error", "-i", path, "-vn", "-ac", "1",
                          "-ar", str(sr), "-f", "s16le", "-"], capture_output=True)
    if out.returncode != 0:
        raise RuntimeError("ffmpeg could not read the file: " + out.stderr.decode(errors="ignore")[-400:])
    return np.frombuffer(out.stdout, np.int16).astype(np.float32) / 32768.0


def _merge_tokens(raw: list[tuple[str, float, float, float]], offset: float) -> list[Word]:
    """Whisper sometimes splits words; glue pieces without a leading space."""
    words: list[Word] = []
    for text, s, e, prob in raw:
        if not text.strip():
            continue
        if words and not text.startswith(" ") and not text.startswith(" "):
            words[-1].text += text.strip()
            words[-1].end = e + offset
            continue
        words.append(Word(text.strip(), s + offset, e + offset, prob=prob))
    # sanitize timings
    for i, w in enumerate(words):
        if w.end <= w.start:
            w.end = w.start + 0.08
        if i and w.start < words[i - 1].start:
            w.start = words[i - 1].start
    return words


def transcribe(path: str, model: str = "large-v3-turbo", language: str = "auto",
               engine: str | None = None, offset: float = 0.0, initial_prompt: str = "",
               progress: Callable[[float, str], None] | None = None,
               cancelled: Callable[[], bool] | None = None) -> list[Word]:
    engine = engine or default_engine()
    lang = None if language in ("auto", "", None) else language
    prog = progress or (lambda f, m: None)
    ensure_ffmpeg_on_path()
    prog(0.0, "Decoding audio…")
    audio = load_audio(path)
    if engine == "mlx-whisper":
        import mlx_whisper
        prog(0.02, "Loading model (MLX)…")
        res = mlx_whisper.transcribe(audio, path_or_hf_repo=MLX_REPOS.get(model, model),
                                     word_timestamps=True, language=lang,
                                     initial_prompt=initial_prompt or None, verbose=None)
        raw = []
        for seg in res.get("segments", []):
            for w in seg.get("words", []) or []:
                raw.append((w["word"], float(w["start"]), float(w["end"]), float(w.get("probability", 1))))
        prog(1.0, "Done")
        return _merge_tokens(raw, offset)

    if engine == "faster-whisper":
        from faster_whisper import WhisperModel
        prog(0.01, "Loading model (downloaded on first run)…")
        name = "large-v3-turbo" if model == "large-v3-turbo" else model
        try:
            wm = WhisperModel(name, device="auto", compute_type="auto")
        except Exception:
            wm = WhisperModel(name, device="cpu", compute_type="int8")
        segments, info = wm.transcribe(audio, language=lang, word_timestamps=True, vad_filter=True,
                                       beam_size=5, initial_prompt=initial_prompt or None,
                                       condition_on_previous_text=False)
        total = max(1e-3, float(info.duration or 1))
        raw = []
        for seg in segments:
            if cancelled and cancelled():
                raise RuntimeError("Cancelled")
            for w in seg.words or []:
                raw.append((w.word, float(w.start), float(w.end), float(w.probability)))
            prog(min(0.99, seg.end / total), f"Transcribed {seg.end:.0f} of {total:.0f} s")
        prog(1.0, "Done")
        return _merge_tokens(raw, offset)

    raise RuntimeError("No speech engine installed. Run install.command again.")
