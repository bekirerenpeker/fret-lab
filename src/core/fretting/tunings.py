"""Tuning presets per string count (low -> high) and note name <-> MIDI ("E2" <-> 40)."""

import re

CUSTOM = "Custom"

# string count -> preset name -> open strings, low -> high
PRESETS: dict[int, dict[str, list[str]]] = {
    6: {
        "Standard": ["E2", "A2", "D3", "G3", "B3", "E4"],
        "Drop D": ["D2", "A2", "D3", "G3", "B3", "E4"],
        "Half step down (Eb)": ["D#2", "G#2", "C#3", "F#3", "A#3", "D#4"],
        "D standard": ["D2", "G2", "C3", "F3", "A3", "D4"],
        "DADGAD": ["D2", "A2", "D3", "G3", "A3", "D4"],
        "Open D": ["D2", "A2", "D3", "F#3", "A3", "D4"],
        "Open G": ["D2", "G2", "D3", "G3", "B3", "D4"],
        "Drop C": ["C2", "G2", "C3", "F3", "A3", "D4"],
    },
    7: {
        "Standard": ["B1", "E2", "A2", "D3", "G3", "B3", "E4"],
        "Drop A": ["A1", "E2", "A2", "D3", "G3", "B3", "E4"],
    },
    4: {
        "Standard": ["E1", "A1", "D2", "G2"],
        "Drop D": ["D1", "A1", "D2", "G2"],
    },
    5: {
        "Standard": ["B0", "E1", "A1", "D2", "G2"],
    },
}
STRING_COUNTS = [4, 5, 6, 7]
BASS_STRING_COUNTS = {4, 5}

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_LETTERS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NOTE = re.compile(r"^\s*([A-Ga-g])\s*(#|b|♯|♭)?\s*(-?\d)\s*$")


def note_name(midi: int) -> str:
    """40 -> "E2" (sharps)."""
    return f"{NAMES[midi % 12]}{midi // 12 - 1}"


def parse_note(text: str) -> int:
    """ "E2", "eb2", "F#3", "Bb1" -> MIDI. Raises ValueError if it isn't a note + octave."""
    match = _NOTE.match(text)
    if not match:
        raise ValueError(f'"{text}" is not a note with an octave, like E2 or F#3')
    letter, accidental, octave = match.groups()
    midi = (int(octave) + 1) * 12 + _LETTERS[letter.upper()]
    if accidental in ("#", "♯"):
        midi += 1
    elif accidental in ("b", "♭"):
        midi -= 1
    if not 0 <= midi <= 127:
        raise ValueError(f'"{text}" is out of range')
    return midi
