"""Hand-over from the Resolve Motion window: `python -m kinecaps.app --hub <file.json>`.

The file holds the open Motion project: its folder, words, frame size and the client's fonts and colors.
"""
from __future__ import annotations

import json
import os
import re

from .model import Style, Word

# where this app's results go inside a Motion project folder
FOLDERS = {"Audio": os.path.join("assets", "audio"), "Renders": "renders", "SRT": "srt", "Projects": "kinecaps"}
_WEIGHTS = (("thin", 100), ("extralight", 200), ("ultralight", 200), ("semibold", 600), ("demibold", 600),
            ("extrabold", 800), ("ultrabold", 800), ("light", 300), ("medium", 500), ("black", 900), ("heavy", 900),
            ("bold", 700), ("regular", 400))
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    if d.get("version") != 1:
        raise ValueError("This project was sent by a newer Resolve Motion. Update KineCaps.")
    if not os.path.isdir(d["folder"]):
        raise ValueError(f"Project folder not found: {d['folder']}")
    d["words"] = [Word(str(w["text"]), float(w["start"]), float(w["end"]), accent=bool(w.get("accent"))) for w in d["words"]]
    return d


def weight(style_name: str | None, default: int) -> int:
    n = (style_name or "").lower().replace(" ", "").replace("-", "")
    return next((w for k, w in _WEIGHTS if k in n), default)


def dress(style: Style, client: dict | None) -> Style:
    """The same animation in the client's fonts and colors."""
    st = style.clone()
    if not client:
        return st
    st.name = f"{client['name']}"
    f, a = client.get("text_font") or {}, client.get("accent_font") or client.get("text_font") or {}
    if f.get("family"):
        st.text.font, st.text.weight = f["family"], weight(f.get("style"), st.text.weight)
    if a.get("family"):
        st.accent.font, st.accent.weight = a["family"], weight(a.get("style"), st.accent.weight)
        st.accent.italic = "italic" in (a.get("style") or "").lower()
    if _HEX.match(client.get("text") or ""):
        st.text.fill.mode, st.text.fill.color = "solid", client["text"]
        st.accent.wipe_color = client["text"]
    if _HEX.match(client.get("accent") or ""):
        st.accent.fill.mode, st.accent.fill.color = "solid", client["accent"]
        st.active.color = st.active.box_color = client["accent"]
    if client.get("upper"):
        st.segmentation.case = "upper"
    return st
