import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from kinecaps.core.model import Style, Word, words_to_json, words_from_json
from kinecaps.core.segment import split_phrases
from kinecaps.core.export import fps_rational, _srt_time


def W(texts, gap=0.05):
    out, t = [], 0.0
    for x in texts:
        out.append(Word(x, t, t + 0.3)); t += 0.3 + gap
    return out


def test_max_words():
    st = Style(); st.segmentation.max_words = 2; st.segmentation.max_chars = 99
    ph = split_phrases(W("раз два три четыре пять".split()), st)
    assert [len(p.words) for p in ph] == [2, 2, 1]


def test_pause_split_and_force_break():
    ws = W("a b c d".split()); ws[2].start += 1.0; ws[2].end += 1.0; ws[3].start += 1; ws[3].end += 1
    st = Style(); st.segmentation.max_words = 9
    assert len(split_phrases(ws, st)) == 2
    ws[1].new_phrase = True
    assert len(split_phrases(ws, st)) == 3


def test_no_overlap_and_accent():
    st = Style()
    ph = split_phrases(W("сегодня покажу невероятный монтаж быстро".split()), st)
    for a, b in zip(ph, ph[1:]):
        assert a.end <= b.start + 1e-9
    assert any(any(p.accents) for p in ph)


def test_roundtrip():
    st = Style(); st.text.size = 0.07; st.accent.fill.color = "#123456"
    st2 = Style.from_json(st.to_json())
    assert st2.text.size == 0.07 and st2.accent.fill.color == "#123456"
    ws = W(["x", "y"]); assert words_from_json(words_to_json(ws))[1].text == "y"


def test_misc():
    assert fps_rational(29.97) == "30000/1001" and fps_rational(25) == "25"
    assert _srt_time(3661.5) == "01:01:01,500"


def test_overlay_goes_to_timeline_bin():
    from types import SimpleNamespace as N
    from kinecaps.core.resolve_bridge import ResolveBridge

    def folder(name):
        f = N(name=name, subs=[], clips=[])
        f.GetName, f.GetSubFolderList = (lambda: name), (lambda: f.subs)
        return f
    root, mine = folder("Master"), folder("Reel 14")
    root.subs.append(mine)
    st = N(cur=root)

    def add(parent, name):
        parent.subs.append(folder(name)); return parent.subs[-1]
    mp = N(GetRootFolder=lambda: root, AddSubFolder=add, GetCurrentFolder=lambda: st.cur,
           SetCurrentFolder=lambda f: setattr(st, "cur", f),
           ImportMedia=lambda ps: st.cur.clips.extend(ps) or list(ps), AppendToTimeline=lambda c: c)
    tl = N(name="Reel 14", AddTrack=lambda k: True, GetTrackCount=lambda k: 2, SetTrackName=lambda *a: True)
    tl.GetName = lambda: tl.name
    b = ResolveBridge()
    b._project = lambda: N(GetMediaPool=lambda: mp)
    b._timeline = lambda: tl
    b.timeline_info = lambda: {"start_frame": 0, "fps": 25.0}
    b.insert_overlay("/a.mov", 0, 10)
    assert mine.clips == ["/a.mov"] and st.cur is root and len(root.subs) == 1
    tl.name = "Reel 15"
    b.insert_overlay("/b.mov", 0, 10)
    assert [f.name for f in root.subs] == ["Reel 14", "Reel 15"]
