"""Data model: words, phrases and the (big) style description.

Everything here is plain dataclasses so that styles can be saved as JSON
presets and the UI can be generated from SCHEMA metadata.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field, asdict, fields, is_dataclass
from typing import Any


# --------------------------------------------------------------------------
# Transcript
# --------------------------------------------------------------------------
@dataclass
class Word:
    text: str
    start: float          # seconds from timeline start
    end: float
    accent: bool = False  # highlighted "hero" word
    new_phrase: bool = False  # force a phrase break before this word
    prob: float = 1.0


@dataclass
class Phrase:
    words: list[Word]
    start: float
    end: float
    index: int = 0
    display: list[str] = field(default_factory=list)   # words as drawn
    accents: list[bool] = field(default_factory=list)  # resolved accent flags

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


# --------------------------------------------------------------------------
# Style
# --------------------------------------------------------------------------
@dataclass
class Fill:
    mode: str = "solid"          # solid | gradient
    color: str = "#FFFFFF"
    color2: str = "#9AD8FF"
    angle: float = 90.0          # gradient angle, degrees (90 = top->bottom)


@dataclass
class Layout:
    pos_x: float = 0.5           # centre of text block, 0..1 of frame width
    pos_y: float = 0.72          # centre of text block, 0..1 of frame height
    max_width: float = 0.82      # fraction of frame width
    align: str = "center"        # left | center | right
    line_spacing: float = 1.0
    word_spacing: float = 0.28   # in em
    max_lines: int = 2


@dataclass
class Segmentation:
    max_words: int = 3
    max_chars: int = 18
    pause_split: float = 0.45    # seconds of silence that starts a new phrase
    min_duration: float = 0.35
    extend_to_next: float = 0.25 # keep phrase on screen up to N s into the gap
    split_on_punct: bool = True
    case: str = "none"           # none | upper | lower
    strip_punct: bool = True


@dataclass
class TextStyle:
    font: str = "Montserrat"
    weight: int = 800
    italic: bool = False
    size: float = 0.055          # fraction of frame height
    tracking: float = 0.0        # letter spacing, % of font size
    fill: Fill = field(default_factory=Fill)
    stroke_width: float = 0.0    # fraction of font size
    stroke_color: str = "#000000"
    shadow: bool = True
    shadow_color: str = "#000000"
    shadow_opacity: float = 0.55
    shadow_blur: float = 0.12    # fraction of font size
    shadow_dx: float = 0.0
    shadow_dy: float = 0.06
    glow: bool = False
    glow_color: str = "#4FC3FF"
    glow_strength: float = 0.8
    glow_radius: float = 0.25


@dataclass
class ActiveWord:
    enabled: bool = True
    color_enabled: bool = True
    color: str = "#FFE14D"
    scale: float = 1.06
    box_enabled: bool = False
    box_color: str = "#7B3BFF"
    box_opacity: float = 1.0
    box_padding: float = 0.14    # fraction of font size
    box_radius: float = 0.22
    upcoming_opacity: float = 1.0  # words not spoken yet
    reveal_words: bool = False   # words appear one by one when spoken
    transition: float = 0.12     # seconds


@dataclass
class Accent:
    enabled: bool = True
    auto: str = "longest"        # off | longest | numbers | keywords
    keywords: str = ""           # comma separated
    min_len: int = 5
    every_phrase: bool = False   # force one accent per phrase
    font: str = "Montserrat"
    weight: int = 900
    italic: bool = False
    size_mult: float = 1.45
    fill: Fill = field(default_factory=lambda: Fill("gradient", "#3FB8FF", "#7BE0FF", 0.0))
    uppercase: bool = False
    own_line: bool = True        # put accent word on its own line
    wipe: bool = True            # colour wipe across letters
    wipe_color: str = "#FFFFFF"
    wipe_duration: float = 0.45
    punch_scale: float = 1.08    # extra pop when accent appears


@dataclass
class Animation:
    in_type: str = "pop"         # none|fade|pop|bounce|slide_up|slide_down|zoom_in|blur_in|typewriter|drop
    in_duration: float = 0.28
    in_ease: str = "out_expo"
    stagger: float = 0.04        # seconds between words
    slide_distance: float = 0.35 # fraction of font size
    blur_amount: float = 0.35    # fraction of font size
    out_type: str = "fade"       # none|fade|pop_out|slide_up|slide_down|blur_out|zoom_out
    out_duration: float = 0.12
    out_ease: str = "in_cubic"
    motion_blur: bool = False


@dataclass
class Box:
    enabled: bool = False
    color: str = "#000000"
    opacity: float = 0.55
    padding_x: float = 0.35      # fraction of font size
    padding_y: float = 0.18
    radius: float = 0.3


@dataclass
class Style:
    name: str = "New style"
    layout: Layout = field(default_factory=Layout)
    segmentation: Segmentation = field(default_factory=Segmentation)
    text: TextStyle = field(default_factory=TextStyle)
    active: ActiveWord = field(default_factory=ActiveWord)
    accent: Accent = field(default_factory=Accent)
    anim: Animation = field(default_factory=Animation)
    box: Box = field(default_factory=Box)

    # ---- (de)serialisation ------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, d: dict) -> "Style":
        return _fill_dataclass(cls(), d)

    @classmethod
    def from_json(cls, s: str) -> "Style":
        return cls.from_dict(json.loads(s))

    def clone(self) -> "Style":
        return copy.deepcopy(self)


def _fill_dataclass(obj: Any, d: dict) -> Any:
    """Update dataclass obj from dict d, tolerating missing/unknown keys."""
    for f in fields(obj):
        if f.name not in d:
            continue
        cur = getattr(obj, f.name)
        val = d[f.name]
        if is_dataclass(cur) and isinstance(val, dict):
            _fill_dataclass(cur, val)
        else:
            try:
                if isinstance(cur, bool):
                    val = bool(val)
                elif isinstance(cur, int):
                    val = int(val)
                elif isinstance(cur, float):
                    val = float(val)
            except (TypeError, ValueError):
                continue
            setattr(obj, f.name, val)
    return obj


def get_path(obj: Any, path: str) -> Any:
    for p in path.split("."):
        obj = getattr(obj, p)
    return obj


def set_path(obj: Any, path: str, value: Any) -> None:
    parts = path.split(".")
    for p in parts[:-1]:
        obj = getattr(obj, p)
    setattr(obj, parts[-1], value)


# --------------------------------------------------------------------------
# Transcript (de)serialisation
# --------------------------------------------------------------------------
def words_to_json(words: list[Word]) -> str:
    return json.dumps([asdict(w) for w in words], ensure_ascii=False, indent=1)


def words_from_json(s: str) -> list[Word]:
    out = []
    for d in json.loads(s):
        out.append(Word(**{k: v for k, v in d.items() if k in Word.__dataclass_fields__}))
    return out
