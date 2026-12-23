"""Talk to a running DaVinci Resolve Studio through its scripting API.

Needs: Resolve Studio, Preferences > System > General > "External scripting using" = Local.
"""
from __future__ import annotations

import glob
import importlib.util
import os
import re
import sys
import time
from typing import Callable

_PATHS = {
    "darwin": (
        "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting",
        "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so",
    ),
    "win32": (
        os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
                     r"Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting"),
        r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll",
    ),
    "linux": ("/opt/resolve/Developer/Scripting", "/opt/resolve/libs/Fusion/fusionscript.so"),
}

BIN_NAME = "KineCaps"
GRAPHICS_BIN = re.compile(r"^\d*[\s_.-]*graphics$", re.I)  # "04_GRAPHICS" in the user's project structure


def graphics_bin(root):
    """The project's own graphics bin, at the top or one level down (same rule as Resolve Motion)."""
    top = root.GetSubFolderList() or []
    for f in [*top, *(s for t in top for s in t.GetSubFolderList() or [])]:
        if GRAPHICS_BIN.match(f.GetName() or ""):
            return f
    return None


def _load_dvr_module():
    try:
        import DaVinciResolveScript as dvr  # type: ignore
        return dvr
    except Exception:
        pass
    key = "darwin" if sys.platform == "darwin" else "win32" if sys.platform.startswith("win") else "linux"
    api, lib = _PATHS[key]
    api = os.environ.get("RESOLVE_SCRIPT_API", api)
    lib = os.environ.get("RESOLVE_SCRIPT_LIB", lib)
    os.environ.setdefault("RESOLVE_SCRIPT_API", api)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", lib)
    mod_path = os.path.join(api, "Modules", "DaVinciResolveScript.py")
    if not os.path.exists(mod_path):
        raise RuntimeError(f"Resolve scripting module not found: {mod_path}")
    spec = importlib.util.spec_from_file_location("DaVinciResolveScript", mod_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["DaVinciResolveScript"] = mod
    spec.loader.exec_module(mod)  # type: ignore
    # the official module replaces itself in sys.modules with the native fusionscript module
    return sys.modules.get("DaVinciResolveScript", mod)


class ResolveBridge:
    def __init__(self):
        self.resolve = None

    # ---- connection ----------------------------------------------------
    def connect(self) -> str:
        dvr = _load_dvr_module()
        r = dvr.scriptapp("Resolve")
        if r is None:
            raise RuntimeError(
                "Resolve is not responding. Open DaVinci Resolve Studio and set\n"
                "Preferences → System → General → External scripting using: Local.")
        self.resolve = r
        return f"{r.GetProductName()} {r.GetVersionString()}"

    @property
    def connected(self) -> bool:
        return self.resolve is not None

    def _project(self):
        if not self.resolve:
            raise RuntimeError("Not connected to Resolve")
        pr = self.resolve.GetProjectManager().GetCurrentProject()
        if not pr:
            raise RuntimeError("No project is open in Resolve")
        return pr

    def _timeline(self):
        tl = self._project().GetCurrentTimeline()
        if not tl:
            raise RuntimeError("No timeline is open in Resolve")
        return tl

    # ---- info ------------------------------------------------------------
    def timeline_info(self) -> dict:
        tl = self._timeline()
        fps = float(tl.GetSetting("timelineFrameRate") or 30)
        w = int(tl.GetSetting("timelineResolutionWidth") or 1920)
        h = int(tl.GetSetting("timelineResolutionHeight") or 1080)
        start = int(tl.GetStartFrame())
        end = int(tl.GetEndFrame())
        return {"name": tl.GetName(), "fps": fps, "width": w, "height": h,
                "start_frame": start, "end_frame": end, "duration": (end - start + 1) / fps}

    # ---- audio -------------------------------------------------------------
    def render_timeline_audio(self, out_dir: str, name: str = "kinecaps_audio",
                              progress: Callable[[float, str], None] | None = None,
                              pump: Callable[[], None] | None = None) -> str:
        """Render the whole current timeline's mix to a WAV file and return its path."""
        pr = self._project()
        os.makedirs(out_dir, exist_ok=True)
        for f in glob.glob(os.path.join(out_dir, name + "*")):
            try:
                os.remove(f)
            except OSError:
                pass
        fmt, codec = None, None
        formats = pr.GetRenderFormats() or {}
        for ext in ("wav", "mov", "mp4"):
            if ext in formats.values():
                codecs = pr.GetRenderCodecs(ext) or {}
                if ext == "wav" and codecs:
                    fmt, codec = ext, list(codecs.values())[0]
                    break
                if ext != "wav":
                    pick = [c for c in codecs.values() if "264" in c or "ProRes" in c]
                    if pick:
                        fmt, codec = ext, pick[0]
                        break
        if not fmt:
            raise RuntimeError("Could not pick an audio render format")
        pr.SetCurrentRenderFormatAndCodec(fmt, codec)
        ok = pr.SetRenderSettings({
            "SelectAllFrames": True,
            "TargetDir": out_dir,
            "CustomName": name,
            "ExportVideo": False,
            "ExportAudio": True,
        })
        if not ok:
            raise RuntimeError("Resolve rejected the render settings")
        jid = pr.AddRenderJob()
        if not jid:
            raise RuntimeError("Resolve did not create the render job")
        pr.StartRendering([jid], False)
        try:
            while pr.IsRenderingInProgress():
                st = pr.GetRenderJobStatus(jid) or {}
                if progress:
                    progress(float(st.get("CompletionPercentage", 0)) / 100.0, "Resolve is rendering audio…")
                if pump:
                    pump()
                time.sleep(0.2)
            st = pr.GetRenderJobStatus(jid) or {}
            if st.get("JobStatus") not in (None, "Complete"):
                raise RuntimeError(f"Audio render: {st.get('JobStatus')} {st.get('Error', '')}")
        finally:
            try:
                pr.DeleteRenderJob(jid)
            except Exception:
                pass
        files = sorted(glob.glob(os.path.join(out_dir, name + "*")), key=os.path.getmtime)
        if not files:
            raise RuntimeError("Audio file did not appear after rendering")
        return files[-1]

    # ---- timeline insert -------------------------------------------------------
    def insert_overlay(self, path: str, offset_seconds: float, frames: int, track_name: str = "Subtitles") -> str:
        pr = self._project()
        tl = self._timeline()
        info = self.timeline_info()
        mp = pr.GetMediaPool()
        root = mp.GetRootFolder()
        # same bin as Resolve Motion: named after the timeline, inside the project's graphics bin if it has one
        bin_name = tl.GetName() or BIN_NAME
        home = graphics_bin(root) or root
        target = next((f for f in home.GetSubFolderList() or [] if f.GetName() == bin_name), None)
        if target is None:
            target = mp.AddSubFolder(home, bin_name)
        before = mp.GetCurrentFolder()
        if target:
            mp.SetCurrentFolder(target)
        try:
            items = mp.ImportMedia([path])
        finally:
            if before:
                mp.SetCurrentFolder(before)
        if not items:
            raise RuntimeError("Resolve did not import the subtitle file")
        item = items[0]
        tl.AddTrack("video")
        idx = tl.GetTrackCount("video")
        try:
            tl.SetTrackName("video", idx, track_name)
        except Exception:
            pass
        rec = info["start_frame"] + int(round(offset_seconds * info["fps"]))
        clip = {"mediaPoolItem": item, "startFrame": 0, "endFrame": max(0, frames - 1),
                "trackIndex": idx, "recordFrame": rec, "mediaType": 1}
        res = mp.AppendToTimeline([clip])
        if not res:
            raise RuntimeError("Resolve did not add the clip to the timeline")
        return f"Added to track V{idx} ({track_name})"
