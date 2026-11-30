"""Instruments of a track's notes: which family each belongs to, its colour, and whether it is switched on.

Every note has an instrument (the model's own name for it; single-instrument models give a fixed one).
Switched-off instruments are left out of notes.json, so every later step sees them as if they were never
there. The switches are per track (notes_instruments.json) and only hold what the user changed: by
default everything is on except the Drums family.
"""

import zlib

import orjson

from core.actions.track import get_track_folder
from core.constants import TRACK_NOTES_INSTRUMENTS_FILENAME

DRUMS = "Drums"
OTHER = "Other"

# the order families are listed in
FAMILIES = [
    "Guitar", "Bass", "Piano", "Voice / Melody", "Chromatic Percussion", "Organ", "Strings", "Ensemble",
    "Brass", "Reed", "Pipe", "Synth Lead", "Synth Pad", "Synth Effects", "Ethnic", "Percussive",
    "Sound Effects", DRUMS, OTHER,
]

# General MIDI: program number // 8 -> family (used by the MT3 family of models)
GM_FAMILIES = [
    "Piano", "Chromatic Percussion", "Organ", "Guitar", "Bass", "Strings", "Ensemble", "Brass",
    "Reed", "Pipe", "Synth Lead", "Synth Pad", "Synth Effects", "Ethnic", "Percussive", "Sound Effects",
]

# General MIDI program names, by program number (0..127)
GM_NAMES = [
    "Acoustic Grand Piano", "Bright Acoustic Piano", "Electric Grand Piano", "Honky-tonk Piano",
    "Electric Piano 1", "Electric Piano 2", "Harpsichord", "Clavinet",
    "Celesta", "Glockenspiel", "Music Box", "Vibraphone", "Marimba", "Xylophone", "Tubular Bells", "Dulcimer",
    "Drawbar Organ", "Percussive Organ", "Rock Organ", "Church Organ", "Reed Organ", "Accordion", "Harmonica",
    "Tango Accordion",
    "Acoustic Guitar (nylon)", "Acoustic Guitar (steel)", "Electric Guitar (jazz)", "Electric Guitar (clean)",
    "Electric Guitar (muted)", "Overdriven Guitar", "Distortion Guitar", "Guitar Harmonics",
    "Acoustic Bass", "Electric Bass (finger)", "Electric Bass (pick)", "Fretless Bass", "Slap Bass 1",
    "Slap Bass 2", "Synth Bass 1", "Synth Bass 2",
    "Violin", "Viola", "Cello", "Contrabass", "Tremolo Strings", "Pizzicato Strings", "Orchestral Harp",
    "Timpani",
    "String Ensemble 1", "String Ensemble 2", "Synth Strings 1", "Synth Strings 2", "Choir Aahs", "Voice Oohs",
    "Synth Choir", "Orchestra Hit",
    "Trumpet", "Trombone", "Tuba", "Muted Trumpet", "French Horn", "Brass Section", "Synth Brass 1",
    "Synth Brass 2",
    "Soprano Sax", "Alto Sax", "Tenor Sax", "Baritone Sax", "Oboe", "English Horn", "Bassoon", "Clarinet",
    "Piccolo", "Flute", "Recorder", "Pan Flute", "Blown Bottle", "Shakuhachi", "Whistle", "Ocarina",
    "Lead 1 (square)", "Lead 2 (sawtooth)", "Lead 3 (calliope)", "Lead 4 (chiff)", "Lead 5 (charang)",
    "Lead 6 (voice)", "Lead 7 (fifths)", "Lead 8 (bass + lead)",
    "Pad 1 (new age)", "Pad 2 (warm)", "Pad 3 (polysynth)", "Pad 4 (choir)", "Pad 5 (bowed)", "Pad 6 (metallic)",
    "Pad 7 (halo)", "Pad 8 (sweep)",
    "FX 1 (rain)", "FX 2 (soundtrack)", "FX 3 (crystal)", "FX 4 (atmosphere)", "FX 5 (brightness)",
    "FX 6 (goblins)", "FX 7 (echoes)", "FX 8 (sci-fi)",
    "Sitar", "Banjo", "Shamisen", "Koto", "Kalimba", "Bagpipe", "Fiddle", "Shanai",
    "Tinkle Bell", "Agogo", "Steel Drums", "Woodblock", "Taiko Drum", "Melodic Tom", "Synth Drum",
    "Reverse Cymbal",
    "Guitar Fret Noise", "Breath Noise", "Seashore", "Bird Tweet", "Telephone Ring", "Helicopter", "Applause",
    "Gunshot",
]

# every name a model can give -> its family (lower case); anything else is Other
_FAMILY_OF: dict[str, str] = {name.lower(): GM_FAMILIES[i // 8] for i, name in enumerate(GM_NAMES)}
_FAMILY_OF.update({
    # fixed names of the single-instrument models
    "guitar": "Guitar",
    "piano": "Piano",
    "melody": "Voice / Melody",
    "notes": OTHER,
    "drums": DRUMS,
    # MuScriptor's instrument groups, as named in muscriptor.py
    "acoustic piano": "Piano",
    "electric piano": "Piano",
    "acoustic guitar": "Guitar",
    "clean electric guitar": "Guitar",
    "distorted electric guitar": "Guitar",
    "acoustic bass": "Bass",
    "electric bass": "Bass",
    "voice": "Voice / Melody",
    "soprano & alto sax": "Reed",
    "tenor sax": "Reed",
    "baritone sax": "Reed",
    "flutes": "Pipe",
    "synth strings": "Ensemble",
    "string ensemble": "Ensemble",
    "chromatic percussion": "Chromatic Percussion",
    "organ": "Organ",
    "synth lead": "Synth Lead",
    "synth pad": "Synth Pad",
})

# distinct colours (readable with the white start line on each note), picked by the instrument's name
PALETTE = [
    "#1e88e5", "#43a047", "#fb8c00", "#8e24aa", "#00acc1", "#d81b60", "#6d4c41", "#3949ab",
    "#7cb342", "#f4511e", "#00897b", "#5e35b1", "#c0ca33", "#546e7a", "#fdd835", "#9e9d24",
]

Switches = dict[str, list[str]]  # {"off": [names], "on": [names]}: only what differs from the default


def family_of(name: str) -> str:
    return _FAMILY_OF.get(name.lower(), OTHER)


def color_of(name: str) -> str:
    """The same colour for an instrument in every track."""
    return PALETTE[zlib.crc32(name.encode()) % len(PALETTE)]


def default_on(name: str) -> bool:
    return family_of(name) != DRUMS


def is_on(name: str, switches: Switches) -> bool:
    if name in switches.get("off", []):
        return False
    if name in switches.get("on", []):
        return True
    return default_on(name)


def load_switches(project_folder: str, track_id: str) -> Switches:
    file = get_track_folder(project_folder, track_id) / TRACK_NOTES_INSTRUMENTS_FILENAME
    return orjson.loads(file.read_bytes()) if file.is_file() else {"off": [], "on": []}


def set_instruments_on(project_folder: str, track_id: str, names: list[str], on: bool) -> None:
    """Switch these instruments on / off (a whole family = all of its instruments)."""
    switches = load_switches(project_folder, track_id)
    off = [n for n in switches.get("off", []) if n not in names]
    on_list = [n for n in switches.get("on", []) if n not in names]
    for name in names:
        if on != default_on(name):
            (on_list if on else off).append(name)
    file = get_track_folder(project_folder, track_id) / TRACK_NOTES_INSTRUMENTS_FILENAME
    file.write_bytes(orjson.dumps({"off": off, "on": on_list}, option=orjson.OPT_INDENT_2))
