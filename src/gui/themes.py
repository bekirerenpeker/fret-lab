"""The themes: named colours (see gui/theme.py for how they are used). A theme lists every name in LIGHT
(Classic Light), or leaves some out and gets LIGHT's for them. The Classic themes are written out colour by
colour; the others are made by palette_theme() from their published palettes.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Theme:
    name: str  # shown when picking one
    dark: bool  # Quasar's dark mode (its components' own dark look)
    colors: dict[str, str] = field(default_factory=dict)  # name -> any CSS colour


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def alpha(color: str, a: float) -> str:
    """A "#rrggbb" colour see-through: rgba(...)."""
    r, g, b = _rgb(color)
    return f"rgba({r}, {g}, {b}, {a})"


def mix(color: str, other: str, t: float) -> str:
    """color moved t (0..1) of the way towards other ("#rrggbb" both): darker / lighter shades."""
    a, b = _rgb(color), _rgb(other)
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


# ----- Classic Light: the app's own colours (the base: every other theme gets these for any it leaves out) -----
# Keppel (teal) scale: the Classic themes' main colour and their tinted backgrounds
KEPPEL = {
    50: "#f0fdfb", 100: "#ccfbf4", 200: "#99f6e9", 300: "#5eeadc", 400: "#2dd4c9", 500: "#13aba3",
    600: "#0d9490", 700: "#0f7674", 800: "#115e5d", 900: "#134e4d", 950: "#042e2f",
}  # fmt: skip

_P = KEPPEL[600]  # primary: every teal in the app (buttons, notes, hand positions, cursors, ...) is made from it

LIGHT = Theme(
    "Classic Light",
    dark=False,
    colors={
        # ----- Quasar brand -----
        "primary": _P,
        "secondary": "#26a69a",
        "accent": "#9c27b0",
        "dark": "#1d1d1d",
        "dark-page": "#121212",
        "positive": "#21ba45",
        "negative": "#c10015",
        "info": "#31ccec",
        "warning": "#f2c037",
        # ----- page -----
        "page": "#ffffff",  # the page's background (dark themes: Quasar's dark-page)
        "card": "#ffffff",  # cards, menus, dialogs, tab panels (dark themes: Quasar's dark)
        "text": "#000000",
        "on-primary": "#ffffff",  # text on filled primary (buttons)
        # ----- text (also labels drawn on the canvases), strongest first -----
        "soft": "#424242",  # secondary text that should still read well
        "muted": "#616161",  # help text, hints
        "faint": "#757575",  # small print
        "subtle": "#9e9e9e",  # icons, "off" labels
        # ----- panels -----
        "warn": "#ff6f00",  # "out of date" banners: text / buttons
        "warn-bg": "#fff8e1",  # ... and their background
        "error-bg": "#ffebee",  # a card with an invalid value
        "selected-bg": mix(_P, "#ffffff", 0.85),  # the picked card in a list
        "swatch-border": "rgba(0, 0, 0, 0.2)",  # around colour swatches
        # ----- timelines (waveforms, piano roll, tab roll, beat lines) -----
        "playhead": "#e53935",
        "outside": "rgba(128, 128, 128, 0.15)",  # before the start / after the end of the track
        "label-bg": KEPPEL[50],  # the strip left of the time area (keys, tuning)
        "label-border": "rgba(0, 0, 0, 0.25)",  # its right edge
        "tooltip-bg": alpha(KEPPEL[950], 0.92),  # dark boxes with a note's name
        "tooltip-text": "#ffffff",
        "lit": "#00c853",  # a clicked note while it sounds
        "lit-text": "#ffffff",
        "stroke-arrow": KEPPEL[800],  # strum directions
        # ----- piano roll (the notes: primary) -----
        "key-white": KEPPEL[50],
        "key-black": KEPPEL[900],
        "key-border": "rgba(0, 0, 0, 0.25)",  # under C and F
        "row-shade": "rgba(128, 128, 128, 0.10)",  # black-key rows
        "octave-line": "rgba(128, 128, 128, 0.35)",
        "note-edge": "#ffffff",  # the line at each note's start
        "harmonic-edge": "#ffea00",  # the frame of a note marked as a harmonic
        "harmonic-rim": KEPPEL[950],  # ... and its dark rim
        # ----- beat lines -----
        "bar-line": "rgba(0, 0, 0, 0.6)",
        "beat-line": "rgba(0, 0, 0, 0.2)",
        "fit-tint": "rgb(255, 152, 0)",  # bars that fit the grid badly (drawn see-through)
        "problem-tint": "rgb(229, 57, 53)",  # bars that are hard to play (drawn see-through)
        # ----- tab roll (how long notes sound: primary) -----
        "string": "rgba(97, 97, 97, 0.55)",  # string lines (also on the fretboard)
        "lane-border": "rgba(0, 0, 0, 0.15)",  # above the hand lane
        "fret-box": "#ffffff",  # behind a fret number
        "fret-text": KEPPEL[950],
        "fret-harmonic": mix(_P, "#000000", 0.35),  # a fretted harmonic's number
        "legato": "#6a1b9a",  # h / p / slide marks
        "left-out": "#e53935",  # notes the fretting left out
        "hand": alpha(_P, 0.15),  # a hand position block (fretted)
        "hand-open": "rgba(128, 128, 128, 0.08)",  # ... (open strings only)
        "hand-edge": "rgba(0, 0, 0, 0.35)",  # its left edge
        # ----- fretboard -----
        "board": "#f4efe8",
        "inlay": "rgba(0, 0, 0, 0.13)",
        "fret-wire": "rgba(0, 0, 0, 0.3)",
        "nut": KEPPEL[900],
        "hand-area": alpha(_P, 0.12),  # the frets the hand covers
        "hand-area-edge": alpha(_P, 0.55),
        "capo": KEPPEL[800],
        "played": "#ff6d00",  # strings / dots just played
        "ringing": _P,  # still ringing from before
        "barre": alpha(KEPPEL[800], 0.6),
        "partial-barre": alpha(KEPPEL[800], 0.42),
        "finger-text": "#ffffff",  # finger numbers on the dots
        "held": alpha(_P, 0.4),  # fingers down, not sounding
        "held-text": mix(_P, "#000000", 0.5),
        # ----- sheet music (alphaTab) -----
        "score-paper": "#ffffff",  # behind the score
        "score-glyph": "#000000",  # notes, clefs, fret numbers, ...
        "score-glyph-secondary": "rgba(0, 0, 0, 0.4)",  # e.g. tied-over fret numbers
        "score-staff-line": "#a5a5a5",
        "score-bar-line": "#222211",
        "score-bar-number": "#c80000",
        "score-info": "#000000",  # title, tempo, tuning
        "score-bar": "rgba(255, 242, 0, 0.25)",  # the bar playing
        "score-beat": alpha(_P, 0.75),  # the beat cursor
        "score-selection": alpha(_P, 0.12),
        "score-highlight": mix(_P, "#000000", 0.2),  # the notes playing
    },
)

# ----- Classic Dark: the app's own colours on dark (the default) -----
_DP = KEPPEL[500]  # primary, a bit lighter: reads better on dark
_TEXT = "#e0e0e0"

DARK = Theme(
    "Classic Dark",
    dark=True,
    colors={
        "primary": _DP,
        "dark": "#0f2322",  # cards, menus, dialogs: a very dark teal
        "dark-page": "#081615",  # the page
        "page": "#081615",
        "card": "#0f2322",
        "text": "#ffffff",
        "negative": "#ef5350",
        "soft": "#d6d6d6",
        "muted": "#b4b4b4",
        "faint": "#9a9a9a",
        "subtle": "#7e7e7e",
        "warn": "#ffb74d",
        "warn-bg": "rgba(255, 152, 0, 0.14)",
        "error-bg": "rgba(239, 83, 80, 0.18)",
        "selected-bg": alpha(_DP, 0.18),
        "swatch-border": "rgba(255, 255, 255, 0.3)",
        "playhead": "#ff5252",
        "outside": "rgba(255, 255, 255, 0.05)",
        "label-bg": "#0f2322",
        "label-border": "rgba(255, 255, 255, 0.18)",
        "tooltip-bg": alpha(KEPPEL[900], 0.96),
        "tooltip-text": "#ffffff",
        "stroke-arrow": KEPPEL[200],
        "key-white": "#18302e",
        "key-black": "#050d0d",
        "key-border": "rgba(255, 255, 255, 0.14)",
        "row-shade": "rgba(255, 255, 255, 0.04)",
        "octave-line": "rgba(255, 255, 255, 0.16)",
        "note-edge": "rgba(255, 255, 255, 0.9)",
        "harmonic-rim": "#000000",
        "bar-line": "rgba(255, 255, 255, 0.55)",
        "beat-line": "rgba(255, 255, 255, 0.14)",
        "problem-tint": "rgb(255, 82, 82)",
        "string": "rgba(200, 200, 200, 0.4)",
        "lane-border": "rgba(255, 255, 255, 0.12)",
        "fret-box": "#081615",
        "fret-text": "#eeeeee",
        "fret-harmonic": mix(_DP, "#ffffff", 0.3),
        "legato": "#ce93d8",
        "left-out": "#ff5252",
        "hand": alpha(_DP, 0.2),
        "hand-open": "rgba(255, 255, 255, 0.06)",
        "hand-edge": "rgba(255, 255, 255, 0.3)",
        "board": "#2a2520",
        "inlay": "rgba(255, 255, 255, 0.14)",
        "fret-wire": "rgba(255, 255, 255, 0.32)",
        "nut": "#bdbdbd",
        "hand-area": alpha(_DP, 0.16),
        "hand-area-edge": alpha(_DP, 0.6),
        "capo": KEPPEL[300],
        "played": "#ff9100",
        "ringing": _DP,
        "barre": alpha(KEPPEL[700], 0.85),
        "partial-barre": alpha(KEPPEL[700], 0.6),
        "held": alpha(_DP, 0.4),
        "held-text": mix(_DP, "#ffffff", 0.6),
        "score-paper": "#0c1d1c",
        "score-glyph": _TEXT,
        "score-glyph-secondary": "rgba(224, 224, 224, 0.45)",
        "score-staff-line": "#6a6a6a",
        "score-bar-line": "#bdbdbd",
        "score-bar-number": "#ff8a80",
        "score-info": _TEXT,
        "score-bar": "rgba(255, 242, 0, 0.14)",
        "score-beat": alpha(_DP, 0.85),
        "score-selection": alpha(_DP, 0.18),
        "score-highlight": mix(_DP, "#ffffff", 0.25),
    },
)

# ----- themes from published palettes -----


def palette_theme(
    name: str,
    *,
    dark: bool,
    page: str,  # the page's background
    card: str,  # cards, menus, dialogs
    raised: str,  # the label strip / white keys (a bit apart from the page)
    deep: str,  # darker than the page (dark themes: black keys, rims)
    text: str,
    soft: str,  # text levels, strongest first
    muted: str,
    faint: str,
    subtle: str,
    primary: str,  # the main accent
    on_primary: str,  # text on it
    red: str,
    orange: str,
    yellow: str,
    green: str,
    purple: str,
) -> Theme:
    """A theme from a palette's few colours ("#rrggbb" each): every named colour is made from these."""
    on_color = deep if dark else "#ffffff"  # text on bright fills (clicked notes, finger numbers)
    return Theme(
        name,
        dark=dark,
        colors={
            "primary": primary,
            "dark": card,
            "dark-page": page,
            "positive": green,
            "negative": red,
            "warning": yellow,
            "page": page,
            "card": card,
            "text": text,
            "on-primary": on_primary,
            "soft": soft,
            "muted": muted,
            "faint": faint,
            "subtle": subtle,
            "warn": orange if dark else mix(orange, "#000000", 0.2),
            "warn-bg": alpha(orange, 0.14 if dark else 0.12),
            "error-bg": alpha(red, 0.16),
            "selected-bg": alpha(primary, 0.18),
            "swatch-border": alpha(text, 0.3),
            "playhead": red,
            "outside": alpha(text, 0.05),
            "label-bg": raised,
            "label-border": alpha(text, 0.2),
            "tooltip-bg": alpha(text, 0.94),
            "tooltip-text": page,
            "lit": green,
            "lit-text": on_color,
            "stroke-arrow": soft,
            "key-white": raised,
            "key-black": deep if dark else soft,
            "key-border": alpha(text, 0.18),
            "row-shade": alpha(text, 0.04),
            "octave-line": alpha(text, 0.18),
            "note-edge": page if dark else "#ffffff",
            "harmonic-edge": yellow,
            "harmonic-rim": deep if dark else text,
            "bar-line": alpha(text, 0.55),
            "beat-line": alpha(text, 0.15),
            "fit-tint": orange,
            "problem-tint": red,
            "string": alpha(text, 0.4),
            "lane-border": alpha(text, 0.12),
            "fret-box": page,
            "fret-text": text,
            "fret-harmonic": primary,
            "legato": purple,
            "left-out": red,
            "hand": alpha(primary, 0.2),
            "hand-open": alpha(text, 0.06),
            "hand-edge": alpha(text, 0.3),
            "board": mix(card, orange, 0.1),
            "inlay": alpha(text, 0.14),
            "fret-wire": alpha(text, 0.32),
            "nut": soft,
            "hand-area": alpha(primary, 0.16),
            "hand-area-edge": alpha(primary, 0.6),
            "capo": soft,
            "played": orange,
            "ringing": primary,
            "barre": alpha(subtle, 0.85),
            "partial-barre": alpha(subtle, 0.6),
            "finger-text": on_color,
            "held": alpha(primary, 0.4),
            "held-text": mix(primary, "#ffffff", 0.5) if dark else mix(primary, "#000000", 0.45),
            "score-paper": page,
            "score-glyph": text,
            "score-glyph-secondary": alpha(text, 0.45),
            "score-staff-line": mix(text, page, 0.55),
            "score-bar-line": mix(text, page, 0.2),
            "score-bar-number": red,
            "score-info": text,
            "score-bar": alpha(yellow, 0.18),
            "score-beat": alpha(primary, 0.8),
            "score-selection": alpha(primary, 0.18),
            "score-highlight": primary,
        },
    )


# Catppuccin (catppuccin.com/palette): mauve as the main colour, pink for legato marks
def _catppuccin(name: str, dark: bool, p: dict[str, str]) -> Theme:
    return palette_theme(
        name,
        dark=dark,
        page=p["base"] if dark else p["mantle"],
        card=p["mantle"] if dark else p["base"],
        raised=p["surface0"] if dark else p["base"],
        deep=p["crust"],
        text=p["text"],
        soft=p["subtext1"],
        muted=p["subtext0"],
        faint=p["overlay2"],
        subtle=p["overlay0"],
        primary=p["mauve"],
        on_primary=p["crust"] if dark else "#ffffff",
        red=p["red"],
        orange=p["peach"],
        yellow=p["yellow"],
        green=p["green"],
        purple=p["pink"],
    )


CATPPUCCIN_LATTE = _catppuccin("Catppuccin Latte (Light)", False, {
    "base": "#eff1f5", "mantle": "#e6e9ef", "crust": "#dce0e8", "surface0": "#ccd0da", "text": "#4c4f69",
    "subtext1": "#5c5f77", "subtext0": "#6c6f85", "overlay2": "#7c7f93", "overlay0": "#9ca0b0",
    "mauve": "#8839ef", "red": "#d20f39", "peach": "#fe640b", "yellow": "#df8e1d", "green": "#40a02b",
    "pink": "#ea76cb",
})  # fmt: skip
CATPPUCCIN_FRAPPE = _catppuccin("Catppuccin Frappé (Dark, soft)", True, {
    "base": "#303446", "mantle": "#292c3c", "crust": "#232634", "surface0": "#414559", "text": "#c6d0f5",
    "subtext1": "#b5bfe2", "subtext0": "#a5adce", "overlay2": "#949cbb", "overlay0": "#737994",
    "mauve": "#ca9ee6", "red": "#e78284", "peach": "#ef9f76", "yellow": "#e5c890", "green": "#a6d189",
    "pink": "#f4b8e4",
})  # fmt: skip
CATPPUCCIN_MACCHIATO = _catppuccin("Catppuccin Macchiato (Dark)", True, {
    "base": "#24273a", "mantle": "#1e2030", "crust": "#181926", "surface0": "#363a4f", "text": "#cad3f5",
    "subtext1": "#b8c0e0", "subtext0": "#a5adcb", "overlay2": "#939ab7", "overlay0": "#6e738d",
    "mauve": "#c6a0f6", "red": "#ed8796", "peach": "#f5a97f", "yellow": "#eed49f", "green": "#a6da95",
    "pink": "#f5bde6",
})  # fmt: skip
CATPPUCCIN_MOCHA = _catppuccin("Catppuccin Mocha (Dark, deepest)", True, {
    "base": "#1e1e2e", "mantle": "#181825", "crust": "#11111b", "surface0": "#313244", "text": "#cdd6f4",
    "subtext1": "#bac2de", "subtext0": "#a6adc8", "overlay2": "#9399b2", "overlay0": "#6c7086",
    "mauve": "#cba6f7", "red": "#f38ba8", "peach": "#fab387", "yellow": "#f9e2af", "green": "#a6e3a1",
    "pink": "#f5c2e7",
})  # fmt: skip


# Rosé Pine (rosepinetheme.com): rose as the main colour, gold for played strings, foam for clicked notes
def _rose_pine(name: str, dark: bool, p: dict[str, str]) -> Theme:
    return palette_theme(
        name,
        dark=dark,
        page=p["base"],
        card=p["surface"],
        raised=p["overlay"],
        deep=mix(p["base"], "#000000", 0.35) if dark else p["highlightHigh"],
        text=p["text"],
        soft=mix(p["text"], p["subtle"], 0.4),
        muted=p["subtle"],
        faint=p["muted"],
        subtle=p["highlightHigh"],
        primary=p["rose"],
        on_primary=p["base"] if dark else "#ffffff",
        red=p["love"],
        orange=p["gold"],
        yellow=p["gold"],
        green=p["foam"],
        purple=p["iris"],
    )


ROSE_PINE = _rose_pine("Rosé Pine (Dark)", True, {
    "base": "#191724", "surface": "#1f1d2e", "overlay": "#26233a", "muted": "#6e6a86", "subtle": "#908caa",
    "text": "#e0def4", "love": "#eb6f92", "gold": "#f6c177", "rose": "#ebbcba", "foam": "#9ccfd8",
    "iris": "#c4a7e7", "highlightHigh": "#524f67",
})  # fmt: skip
ROSE_PINE_MOON = _rose_pine("Rosé Pine Moon (Dark, softer)", True, {
    "base": "#232136", "surface": "#2a273f", "overlay": "#393552", "muted": "#6e6a86", "subtle": "#908caa",
    "text": "#e0def4", "love": "#eb6f92", "gold": "#f6c177", "rose": "#ea9a97", "foam": "#9ccfd8",
    "iris": "#c4a7e7", "highlightHigh": "#56526e",
})  # fmt: skip
ROSE_PINE_DAWN = _rose_pine("Rosé Pine Dawn (Light)", False, {
    "base": "#faf4ed", "surface": "#fffaf3", "overlay": "#f2e9e1", "muted": "#9893a5", "subtle": "#797593",
    "text": "#575279", "love": "#b4637a", "gold": "#ea9d34", "rose": "#d7827e", "foam": "#56949f",
    "iris": "#907aa9", "highlightHigh": "#cecacd",
})  # fmt: skip

# Nord (nordtheme.com): frost blue as the main colour
NORD = palette_theme(
    "Nord (Dark)",
    dark=True,
    page="#2e3440",
    card="#3b4252",
    raised="#434c5e",
    deep="#242933",
    text="#eceff4",
    soft="#d8dee9",
    muted="#b8c0ce",
    faint="#97a1b3",
    subtle="#7b88a1",
    primary="#88c0d0",
    on_primary="#2e3440",
    red="#bf616a",
    orange="#d08770",
    yellow="#ebcb8b",
    green="#a3be8c",
    purple="#b48ead",
)


# Tokyo Night (github.com/folke/tokyonight.nvim): blue as the main colour
def _tokyo_night(name: str, page: str, card: str, raised: str, deep: str) -> Theme:
    return palette_theme(
        name,
        dark=True,
        page=page,
        card=card,
        raised=raised,
        deep=deep,
        text="#c0caf5",
        soft="#a9b1d6",
        muted="#8e95bc",
        faint="#737aa2",
        subtle="#565f89",
        primary="#7aa2f7",
        on_primary=deep,
        red="#f7768e",
        orange="#ff9e64",
        yellow="#e0af68",
        green="#9ece6a",
        purple="#bb9af7",
    )


TOKYO_NIGHT = _tokyo_night("Tokyo Night (Dark)", "#1a1b26", "#16161e", "#292e42", "#101014")
TOKYO_NIGHT_STORM = _tokyo_night("Tokyo Night Storm (Dark, softer)", "#24283b", "#1f2335", "#292e42", "#16161e")
TOKYO_NIGHT_DAY = palette_theme(
    "Tokyo Night Day (Light)",
    dark=False,
    page="#e1e2e7",
    card="#ececf0",
    raised="#e9e9ed",
    deep="#c4c8da",
    text="#3760bf",
    soft="#4f62a8",
    muted="#6172b0",
    faint="#848cb5",
    subtle="#a8aecb",
    primary="#2e7de9",
    on_primary="#ffffff",
    red="#f52a65",
    orange="#b15c00",
    yellow="#c29a2e",
    green="#587539",
    purple="#9854f1",
)

# Everforest (github.com/sainnhe/everforest, medium): green as the main colour, aqua for clicked notes
EVERFOREST_DARK = palette_theme(
    "Everforest Dark",
    dark=True,
    page="#2d353b",
    card="#343f44",
    raised="#3d484d",
    deep="#232a2e",
    text="#d3c6aa",
    soft="#bcbda4",
    muted="#9da9a0",
    faint="#859289",
    subtle="#7a8478",
    primary="#a7c080",
    on_primary="#2d353b",
    red="#e67e80",
    orange="#e69875",
    yellow="#dbbc7f",
    green="#83c092",
    purple="#d699b6",
)
EVERFOREST_LIGHT = palette_theme(
    "Everforest Light",
    dark=False,
    page="#f4f0d9",
    card="#fdf6e3",
    raised="#fdf6e3",
    deep="#e6e2cc",
    text="#5c6a72",
    soft="#6a7a75",
    muted="#829181",
    faint="#939f91",
    subtle="#a6b0a0",
    primary="#8da101",
    on_primary="#ffffff",
    red="#f85552",
    orange="#f57d26",
    yellow="#dfa000",
    green="#35a77c",
    purple="#df69ba",
)

# Kanagawa (github.com/rebelot/kanagawa.nvim): blue as the main colour
KANAGAWA_WAVE = palette_theme(
    "Kanagawa Wave (Dark)",
    dark=True,
    page="#1f1f28",
    card="#181820",
    raised="#2a2a37",
    deep="#16161d",
    text="#dcd7ba",
    soft="#c8c093",
    muted="#a09d86",
    faint="#727169",
    subtle="#54546d",
    primary="#7e9cd8",
    on_primary="#16161d",
    red="#e46876",
    orange="#ffa066",
    yellow="#e6c384",
    green="#98bb6c",
    purple="#957fb8",
)
KANAGAWA_DRAGON = palette_theme(
    "Kanagawa Dragon (Dark, muted)",
    dark=True,
    page="#181616",
    card="#12120f",
    raised="#282727",
    deep="#0d0c0c",
    text="#c5c9c5",
    soft="#a6a69c",
    muted="#9e9b93",
    faint="#7a8382",
    subtle="#625e5a",
    primary="#8ba4b0",
    on_primary="#0d0c0c",
    red="#c4746e",
    orange="#b6927b",
    yellow="#c4b28a",
    green="#87a987",
    purple="#a292a3",
)
KANAGAWA_LOTUS = palette_theme(
    "Kanagawa Lotus (Light)",
    dark=False,
    page="#f2ecbc",
    card="#f6f1d0",
    raised="#e5ddb0",
    deep="#d5cea3",
    text="#545464",
    soft="#43436c",
    muted="#716e61",
    faint="#8a8980",
    subtle="#a09cac",
    primary="#4d699b",
    on_primary="#ffffff",
    red="#c84053",
    orange="#cc6d00",
    yellow="#de9800",
    green="#6f894e",
    purple="#624c83",
)

# in the settings' order
THEMES: dict[str, Theme] = {
    "classic-dark": DARK,
    "classic-light": LIGHT,
    "catppuccin-latte": CATPPUCCIN_LATTE,
    "catppuccin-frappe": CATPPUCCIN_FRAPPE,
    "catppuccin-macchiato": CATPPUCCIN_MACCHIATO,
    "catppuccin-mocha": CATPPUCCIN_MOCHA,
    "rose-pine": ROSE_PINE,
    "rose-pine-moon": ROSE_PINE_MOON,
    "rose-pine-dawn": ROSE_PINE_DAWN,
    "nord": NORD,
    "tokyo-night": TOKYO_NIGHT,
    "tokyo-night-storm": TOKYO_NIGHT_STORM,
    "tokyo-night-day": TOKYO_NIGHT_DAY,
    "everforest-dark": EVERFOREST_DARK,
    "everforest-light": EVERFOREST_LIGHT,
    "kanagawa-wave": KANAGAWA_WAVE,
    "kanagawa-dragon": KANAGAWA_DRAGON,
    "kanagawa-lotus": KANAGAWA_LOTUS,
}
DEFAULT_THEME = "classic-dark"
