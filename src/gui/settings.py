"""App-wide settings, kept in app.storage.general: the playback choices (also changed in the players) and the
editing shortcuts. The theme is in gui/theme.py. Edited in the Settings dialog (gui/shared/settings_dialog.py).
"""

from nicegui import app

# ----- playback -----
INSTRUMENT_KEY = "synth_instrument"  # the synth's General MIDI program
SPEED_KEY = "playback_speed"  # the players' speed
METRONOME_VOLUME_KEY = "metronome_volume"

# General MIDI programs the synth offers (all in GeneralUser GS)
INSTRUMENTS: dict[int, str] = {
    0: "Piano",
    24: "Nylon guitar",
    25: "Steel guitar",
    27: "Electric guitar (clean)",
    33: "Bass (fingered)",
    81: "Synth",
}
DEFAULT_INSTRUMENT = 24
SPEED_MIN, SPEED_MAX, SPEED_STEP = 0.25, 1.5, 0.05  # as the players' speed slider (audio_view.js)
DEFAULT_SPEED = 1.0
DEFAULT_METRONOME_VOLUME = 0.6  # 0..1

# ----- editing shortcuts (Quantized tab: hold over notes; with Shift: undo) -----
HARMONIC_SHORTCUT_KEY = "shortcut_harmonic"  # mark notes as harmonics
HIDE_SHORTCUT_KEY = "shortcut_hide"  # hide notes
DEFAULT_HARMONIC_SHORTCUT = "H"
DEFAULT_HIDE_SHORTCUT = "X"


def instrument() -> int:
    value = app.storage.general.get(INSTRUMENT_KEY, DEFAULT_INSTRUMENT)
    return value if value in INSTRUMENTS else DEFAULT_INSTRUMENT


def speed() -> float:
    value = app.storage.general.get(SPEED_KEY, DEFAULT_SPEED)
    return value if isinstance(value, (int, float)) and SPEED_MIN <= value <= SPEED_MAX else DEFAULT_SPEED


def metronome_volume() -> float:
    value = app.storage.general.get(METRONOME_VOLUME_KEY, DEFAULT_METRONOME_VOLUME)
    return value if isinstance(value, (int, float)) and 0 <= value <= 1 else DEFAULT_METRONOME_VOLUME


def valid_shortcut(letter: str) -> bool:
    """A shortcut is one letter A-Z."""
    return len(letter) == 1 and "A" <= letter.upper() <= "Z"


def harmonic_shortcut() -> str:
    value = str(app.storage.general.get(HARMONIC_SHORTCUT_KEY, DEFAULT_HARMONIC_SHORTCUT))
    return value.upper() if valid_shortcut(value) else DEFAULT_HARMONIC_SHORTCUT


def hide_shortcut() -> str:
    value = str(app.storage.general.get(HIDE_SHORTCUT_KEY, DEFAULT_HIDE_SHORTCUT))
    value = value.upper() if valid_shortcut(value) else DEFAULT_HIDE_SHORTCUT
    if value == harmonic_shortcut():  # never the same key for both
        return DEFAULT_HIDE_SHORTCUT if harmonic_shortcut() != DEFAULT_HIDE_SHORTCUT else DEFAULT_HARMONIC_SHORTCUT
    return value
