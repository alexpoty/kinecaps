"""Declarative description of every style control shown in the UI.

Each entry: (path, label, kind, options)
kind: float | int | bool | color | font | choice | text
"""

EASES = [
    ("linear", "Linear"),
    ("out_cubic", "Ease out"),
    ("in_cubic", "Ease in"),
    ("in_out_cubic", "Ease in/out"),
    ("out_quint", "Very smooth (quint)"),
    ("out_expo", "Snappy-smooth (expo)"),
    ("out_back", "Overshoot"),
    ("out_elastic", "Spring"),
    ("out_bounce", "Bounce"),
]

IN_TYPES = [
    ("none", "None"), ("fade", "Fade"), ("pop", "Pop (scale)"),
    ("bounce", "Jump"), ("slide_up", "Slide up"), ("slide_down", "Slide down"),
    ("zoom_in", "Zoom in"), ("blur_in", "Blur in"),
    ("typewriter", "Typewriter"), ("drop", "Drop & rotate"),
]

OUT_TYPES = [
    ("none", "None (cut)"), ("fade", "Fade out"), ("pop_out", "Pop out"),
    ("slide_up", "Slide up"), ("slide_down", "Slide down"),
    ("blur_out", "Blur out"), ("zoom_out", "Zoom out"),
]

FILL = lambda p: [  # noqa: E731
    (f"{p}.mode", "Fill", "choice", {"items": [("solid", "Color"), ("gradient", "Gradient")]}),
    (f"{p}.color", "Color 1", "color", {}),
    (f"{p}.color2", "Color 2", "color", {}),
    (f"{p}.angle", "Gradient angle", "float", {"min": 0, "max": 360, "step": 5}),
]

SCHEMA = [
    ("Text", [
        ("Font", [
            ("text.font", "Font", "font", {}),
            ("text.weight", "Weight", "int", {"min": 100, "max": 900, "step": 100}),
            ("text.italic", "Italic", "bool", {}),
            ("text.size", "Size (fraction of frame height)", "float", {"min": 0.01, "max": 0.2, "step": 0.002, "dec": 3}),
            ("text.tracking", "Tracking, %", "float", {"min": -10, "max": 40, "step": 0.5}),
        ]),
        ("Fill", FILL("text.fill")),
        ("Stroke", [
            ("text.stroke_width", "Width", "float", {"min": 0, "max": 0.3, "step": 0.01}),
            ("text.stroke_color", "Color", "color", {}),
        ]),
        ("Shadow", [
            ("text.shadow", "Enable", "bool", {}),
            ("text.shadow_color", "Color", "color", {}),
            ("text.shadow_opacity", "Opacity", "float", {"min": 0, "max": 1, "step": 0.05}),
            ("text.shadow_blur", "Blur", "float", {"min": 0, "max": 1, "step": 0.01}),
            ("text.shadow_dx", "Offset X", "float", {"min": -0.5, "max": 0.5, "step": 0.01}),
            ("text.shadow_dy", "Offset Y", "float", {"min": -0.5, "max": 0.5, "step": 0.01}),
        ]),
        ("Glow", [
            ("text.glow", "Enable", "bool", {}),
            ("text.glow_color", "Color", "color", {}),
            ("text.glow_strength", "Strength", "float", {"min": 0, "max": 3, "step": 0.05}),
            ("text.glow_radius", "Radius", "float", {"min": 0.02, "max": 1.5, "step": 0.01}),
        ]),
        ("Background box", [
            ("box.enabled", "Enable", "bool", {}),
            ("box.color", "Color", "color", {}),
            ("box.opacity", "Opacity", "float", {"min": 0, "max": 1, "step": 0.05}),
            ("box.padding_x", "Padding X", "float", {"min": 0, "max": 2, "step": 0.02}),
            ("box.padding_y", "Padding Y", "float", {"min": 0, "max": 2, "step": 0.02}),
            ("box.radius", "Corner radius", "float", {"min": 0, "max": 2, "step": 0.02}),
        ]),
    ]),
    ("Active word", [
        ("Highlight the spoken word", [
            ("active.enabled", "Enable", "bool", {}),
            ("active.color_enabled", "Change color", "bool", {}),
            ("active.color", "Color", "color", {}),
            ("active.scale", "Scale", "float", {"min": 0.5, "max": 2, "step": 0.01}),
            ("active.transition", "Transition, s", "float", {"min": 0, "max": 0.5, "step": 0.01}),
            ("active.box_enabled", "Box behind word", "bool", {}),
            ("active.box_color", "Box color", "color", {}),
            ("active.box_opacity", "Box opacity", "float", {"min": 0, "max": 1, "step": 0.05}),
            ("active.box_padding", "Box padding", "float", {"min": 0, "max": 1, "step": 0.01}),
            ("active.box_radius", "Box radius", "float", {"min": 0, "max": 1, "step": 0.01}),
            ("active.upcoming_opacity", "Opacity of upcoming words", "float", {"min": 0, "max": 1, "step": 0.05}),
            ("active.reveal_words", "Reveal words as spoken", "bool", {}),
        ]),
    ]),
    ("Accent", [
        ("Key word of the phrase", [
            ("accent.enabled", "Enable", "bool", {}),
            ("accent.auto", "Auto pick", "choice", {"items": [
                ("off", "Manual only"), ("longest", "Longest word"),
                ("numbers", "Numbers"), ("keywords", "Keywords")]}),
            ("accent.keywords", "Keywords (comma separated)", "text", {}),
            ("accent.min_len", "Min. word length", "int", {"min": 1, "max": 20}),
            ("accent.every_phrase", "In every phrase", "bool", {}),
            ("accent.own_line", "On its own line", "bool", {}),
            ("accent.uppercase", "UPPERCASE", "bool", {}),
        ]),
        ("Accent font", [
            ("accent.font", "Font", "font", {}),
            ("accent.weight", "Weight", "int", {"min": 100, "max": 900, "step": 100}),
            ("accent.italic", "Italic", "bool", {}),
            ("accent.size_mult", "Size multiplier", "float", {"min": 0.5, "max": 4, "step": 0.05}),
            ("accent.punch_scale", "Extra punch on entry", "float", {"min": 1, "max": 2, "step": 0.01}),
        ]),
        ("Accent fill", FILL("accent.fill")),
        ("Color wipe across letters", [
            ("accent.wipe", "Enable", "bool", {}),
            ("accent.wipe_color", "Wipe color", "color", {}),
            ("accent.wipe_duration", "Duration, s", "float", {"min": 0.05, "max": 2, "step": 0.05}),
        ]),
    ]),
    ("Animation", [
        ("Entrance", [
            ("anim.in_type", "Type", "choice", {"items": IN_TYPES}),
            ("anim.in_duration", "Duration, s", "float", {"min": 0, "max": 1.5, "step": 0.01}),
            ("anim.in_ease", "Easing", "choice", {"items": EASES}),
            ("anim.stagger", "Delay between words, s", "float", {"min": 0, "max": 0.5, "step": 0.01}),
            ("anim.slide_distance", "Slide distance", "float", {"min": 0, "max": 3, "step": 0.05}),
            ("anim.blur_amount", "Blur amount", "float", {"min": 0, "max": 2, "step": 0.05}),
            ("anim.motion_blur", "Motion blur", "bool", {}),
        ]),
        ("Exit", [
            ("anim.out_type", "Type", "choice", {"items": OUT_TYPES}),
            ("anim.out_duration", "Duration, s", "float", {"min": 0, "max": 1.5, "step": 0.01}),
            ("anim.out_ease", "Easing", "choice", {"items": EASES}),
        ]),
    ]),
    ("Layout", [
        ("Position", [
            ("layout.pos_x", "Center X", "float", {"min": 0, "max": 1, "step": 0.01}),
            ("layout.pos_y", "Center Y", "float", {"min": 0, "max": 1, "step": 0.01}),
            ("layout.max_width", "Max width", "float", {"min": 0.1, "max": 1, "step": 0.01}),
            ("layout.align", "Alignment", "choice", {"items": [("left", "Left"), ("center", "Center"), ("right", "Right")]}),
            ("layout.line_spacing", "Line spacing", "float", {"min": 0.5, "max": 2.5, "step": 0.05}),
            ("layout.word_spacing", "Word spacing", "float", {"min": 0, "max": 1.5, "step": 0.02}),
            ("layout.max_lines", "Max lines", "int", {"min": 1, "max": 4}),
        ]),
        ("Phrase splitting", [
            ("segmentation.max_words", "Words per phrase (max)", "int", {"min": 1, "max": 12}),
            ("segmentation.max_chars", "Characters per phrase (max)", "int", {"min": 4, "max": 80}),
            ("segmentation.pause_split", "Split on pause, s", "float", {"min": 0.05, "max": 3, "step": 0.05}),
            ("segmentation.split_on_punct", "Split on punctuation", "bool", {}),
            ("segmentation.min_duration", "Min. phrase duration, s", "float", {"min": 0, "max": 2, "step": 0.05}),
            ("segmentation.extend_to_next", "Hold on screen during pause, s", "float", {"min": 0, "max": 2, "step": 0.05}),
            ("segmentation.case", "Case", "choice", {"items": [("none", "As is"), ("upper", "UPPERCASE"), ("lower", "lowercase")]}),
            ("segmentation.strip_punct", "Remove punctuation", "bool", {}),
        ]),
    ]),
]

# Paths whose change requires re-segmenting the transcript into phrases
RESEGMENT_PATHS = {p for _, groups in SCHEMA for _, items in groups for p, *_ in items
                   if p.startswith("segmentation.") or p.startswith("accent.auto")
                   or p in ("accent.keywords", "accent.min_len", "accent.every_phrase", "accent.enabled")}
