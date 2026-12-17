"""App-wide settings and preferences, kept in settings.json in the app's folder (git-ignored): the theme, the
playback choices (also changed in the players), the editing shortcuts and the last opened project. Edited in
the Settings dialog (gui/shared/settings_dialog.py).

DEFAULTS is the only place the defaults are written. The file is read once, when this module is first imported
(gui/main.py imports it before anything else): made with DEFAULTS if it isn't there, and any setting missing
from it (an older file) added. From then on everything reads the settings from here; a value edited by hand into
something unusable falls back to its default.
"""

import os
from pathlib import Path

import orjson

from gui.themes import THEMES

SETTINGS_FILE = Path(__file__).resolve().parents[2] / "settings.json"  # the repo root (next to src/)

# ----- the settings' names -----
THEME_KEY = "theme"  # the theme's key in THEMES (gui/themes.py)
INSTRUMENT_KEY = "synth_instrument"  # the synth's General MIDI program
SPEED_KEY = "playback_speed"  # the players' speed
METRONOME_VOLUME_KEY = "metronome_volume"  # 0..1
HARMONIC_SHORTCUT_KEY = "shortcut_harmonic"  # Quantized tab: hold over notes to mark them as harmonics
HIDE_SHORTCUT_KEY = "shortcut_hide"  # ... to hide them (both: with Shift, undo)
LAST_PROJECT_KEY = "last_project"  # folder, or None

DEFAULTS: dict = {
    THEME_KEY: "classic-dark",
    INSTRUMENT_KEY: 24,  # nylon guitar
    SPEED_KEY: 1.0,
    METRONOME_VOLUME_KEY: 0.6,
    HARMONIC_SHORTCUT_KEY: "H",
    HIDE_SHORTCUT_KEY: "X",
    LAST_PROJECT_KEY: None,
}

# General MIDI programs the synth offers (all in GeneralUser GS)
INSTRUMENTS: dict[int, str] = {
    0: "Piano",
    24: "Nylon guitar",
    25: "Steel guitar",
    27: "Electric guitar (clean)",
    33: "Bass (fingered)",
    81: "Synth",
}
SPEED_MIN, SPEED_MAX, SPEED_STEP = 0.25, 1.5, 0.05  # as the players' speed slider (audio_view.js)


# ----- the file -----


def _save() -> None:
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_bytes(orjson.dumps(_values, option=orjson.OPT_INDENT_2))
    os.replace(tmp, SETTINGS_FILE)


def _load() -> tuple[dict, dict]:
    """(the settings: the file's, completed with DEFAULTS; what the file had)."""
    stored = {}
    if SETTINGS_FILE.is_file():
        try:
            stored = orjson.loads(SETTINGS_FILE.read_bytes())
        except orjson.JSONDecodeError:
            stored = {}  # broken by hand: start over with the defaults
        if not isinstance(stored, dict):
            stored = {}
    return {**DEFAULTS, **stored}, stored


_values, _stored = _load()
if set(_values) != set(_stored):
    _save()  # first run (or settings added since): the file has every setting, to look at / edit


def get(key: str):
    return _values[key]


def put(key: str, value) -> None:
    """Change one setting and save the file."""
    _values[key] = value
    _save()


# ----- the settings, checked (an unusable value: its default) -----


def _checked(key: str, ok) -> object:
    value = _values.get(key)
    return value if ok(value) else DEFAULTS[key]


def theme() -> str:
    return _checked(THEME_KEY, lambda v: v in THEMES)


def instrument() -> int:
    return _checked(INSTRUMENT_KEY, lambda v: v in INSTRUMENTS)


def _number_in(low: float, high: float):
    return lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and low <= v <= high


def speed() -> float:
    return _checked(SPEED_KEY, _number_in(SPEED_MIN, SPEED_MAX))


def metronome_volume() -> float:
    return _checked(METRONOME_VOLUME_KEY, _number_in(0, 1))


def valid_shortcut(letter) -> bool:
    """A shortcut is one letter A-Z."""
    return isinstance(letter, str) and len(letter) == 1 and "A" <= letter.upper() <= "Z"


def _shortcuts() -> tuple[str, str]:
    harmonic = _checked(HARMONIC_SHORTCUT_KEY, valid_shortcut).upper()
    hide = _checked(HIDE_SHORTCUT_KEY, valid_shortcut).upper()
    if harmonic == hide:  # never the same key for both
        return DEFAULTS[HARMONIC_SHORTCUT_KEY], DEFAULTS[HIDE_SHORTCUT_KEY]
    return harmonic, hide


def harmonic_shortcut() -> str:
    return _shortcuts()[0]


def hide_shortcut() -> str:
    return _shortcuts()[1]


def last_project() -> str | None:
    """The project opened last time, if it is still there (else it is forgotten: the app starts on the home page
    without a project)."""
    from core.actions.project import is_project_valid

    folder = _values.get(LAST_PROJECT_KEY)
    if isinstance(folder, str) and is_project_valid(folder):
        return folder
    if folder is not None:
        put(LAST_PROJECT_KEY, None)
    return None
