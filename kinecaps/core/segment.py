"""Split a word-level transcript into short on-screen phrases and pick accents."""
from __future__ import annotations

import re

from .model import Phrase, Style, Word

_PUNCT_END = re.compile(r"[.!?…;:]+[\"»”')]*$")
_PUNCT_COMMA = re.compile(r"[,—–-]+[\"»”')]*$")
_STRIP = re.compile(r"^[\"«“'(\[]+|[\"»”'),.!?…;:\]]+$")
_NUM = re.compile(r"\d")

# Short words that should not end a phrase alone (RU/UA/EN prepositions etc.)
_GLUE = {
    "и", "а", "но", "в", "во", "на", "с", "со", "к", "ко", "у", "о", "об", "от", "до", "по",
    "за", "из", "не", "ни", "же", "ли", "бы", "то", "що", "і", "й", "та", "із", "зі",
    "a", "an", "the", "to", "of", "in", "on", "at", "and", "or", "but", "for", "with", "my", "your",
}


def clean_word(text: str, style: Style) -> str:
    seg = style.segmentation
    t = text.strip()
    if seg.strip_punct:
        t = _STRIP.sub("", t) or t
    if seg.case == "upper":
        t = t.upper()
    elif seg.case == "lower":
        t = t.lower()
    return t


def split_phrases(words: list[Word], style: Style, manual: bool = False) -> list[Phrase]:
    """manual=True: break only where the user marked new_phrase (phrases were edited by hand)."""
    seg = style.segmentation
    phrases: list[list[Word]] = []
    cur: list[Word] = []
    chars = 0

    def flush():
        nonlocal cur, chars
        if cur:
            phrases.append(cur)
        cur, chars = [], 0

    for i, w in enumerate(words):
        if not w.text.strip():
            continue
        if cur and manual:
            if w.new_phrase:
                flush()
        elif cur:
            prev = cur[-1]
            gap = w.start - prev.end
            too_long = len(cur) >= seg.max_words or chars + 1 + len(w.text) > seg.max_chars
            punct = seg.split_on_punct and (
                _PUNCT_END.search(prev.text) or (_PUNCT_COMMA.search(prev.text) and len(cur) >= 2))
            if w.new_phrase or gap >= seg.pause_split or punct:
                flush()
            elif too_long:
                # don't leave a dangling short "glue" word at the end of a phrase
                if len(cur) > 1 and cur[-1].text.lower().strip(",.") in _GLUE and not w.new_phrase:
                    carry = cur.pop()
                    flush()
                    cur, chars = [carry], len(carry.text)
                else:
                    flush()
        cur.append(w)
        chars += (1 if chars else 0) + len(w.text)
    flush()

    out: list[Phrase] = []
    for i, ws in enumerate(phrases):
        start, end = ws[0].start, ws[-1].end
        p = Phrase(words=ws, start=start, end=end, index=i)
        p.display = [clean_word(w.text, style) for w in ws]
        out.append(p)

    # timing: min duration + hold into following gap
    for i, p in enumerate(out):
        nxt = out[i + 1].start if i + 1 < len(out) else None
        end = max(p.end, p.start + seg.min_duration)
        end = end + seg.extend_to_next
        if nxt is not None:
            end = min(end, nxt)
        p.end = end

    pick_accents(out, style)
    return out


def pick_accents(phrases: list[Phrase], style: Style) -> None:
    acc = style.accent
    kws = {k.strip().lower() for k in acc.keywords.split(",") if k.strip()}
    for p in phrases:
        flags = [bool(w.accent) for w in p.words]
        if acc.enabled and not any(flags) and acc.auto != "off":
            cands = []
            for i, (w, d) in enumerate(zip(p.words, p.display)):
                bare = re.sub(r"\W", "", d.lower())
                if acc.auto == "numbers" and _NUM.search(d):
                    cands.append((len(bare), i))
                elif acc.auto == "keywords" and bare in kws:
                    cands.append((len(bare), i))
                elif acc.auto == "longest" and len(bare) >= acc.min_len and bare not in _GLUE:
                    cands.append((len(bare), i))
            if not cands and acc.every_phrase and p.words:
                cands = [(len(d), i) for i, d in enumerate(p.display)]
            if cands and (len(p.words) > 1 or acc.every_phrase):
                flags[max(cands)[1]] = True
        if not acc.enabled:
            flags = [False] * len(flags)
        p.accents = flags
        if acc.uppercase:
            p.display = [d.upper() if f else d for d, f in zip(p.display, flags)]


def freeze(words: list[Word], phrases: list[Phrase]) -> None:
    """Store the current grouping in the words so it survives manual edits."""
    firsts = {id(p.words[0]) for p in phrases if p.words}
    for w in words:
        w.new_phrase = id(w) in firsts


def retime(words: list[Word], old_s: float, old_e: float, new_s: float, new_e: float) -> None:
    """Linearly map word times of one phrase from [old_s, old_e] to [new_s, new_e]."""
    span = max(1e-3, old_e - old_s)
    k = (new_e - new_s) / span
    for w in words:
        w.start = new_s + (w.start - old_s) * k
        w.end = new_s + (w.end - old_s) * k


def set_phrase_text(words: list[Word], phrase: Phrase, text: str) -> None:
    """Replace a phrase's words by new text, keeping its time span (even split if count changes)."""
    toks = text.split()
    old = phrase.words
    if not old:
        return
    i0 = next(i for i, w in enumerate(words) if w is old[0])
    s, e = old[0].start, old[-1].end
    if len(toks) == len(old):
        for w, t in zip(old, toks):
            w.text = t
        return
    del words[i0:i0 + len(old)]
    if not toks:
        return
    total = sum(max(1, len(t)) for t in toks)
    t = s
    new = []
    for tok in toks:
        d = (e - s) * max(1, len(tok)) / total
        new.append(Word(tok, t, t + d * 0.92))
        t += d
    new[0].new_phrase = True
    words[i0:i0] = new
