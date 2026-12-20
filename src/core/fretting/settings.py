from dataclasses import dataclass, field

from core.fretting.harmonics import DEFAULT_NODES
from core.fretting.tunings import BASS_STRING_COUNTS, PRESETS, parse_note
from core.processing.models import ui

FRETTING_SETTINGS_KEY = "fretting"  # Region.settings["fretting"]

MAX_FRET_GUITAR = 19
MAX_FRET_BASS = 20


def default_max_fret(strings: int) -> int:
    return MAX_FRET_BASS if strings in BASS_STRING_COUNTS else MAX_FRET_GUITAR


@dataclass
class FrettingSetup:
    """The instrument (the "Calculate fretting…" dialog; one per track)."""

    strings: int = 6
    preset: str = "Standard"  # a name in PRESETS[strings], or CUSTOM
    tuning: list[str] = field(default_factory=lambda: list(PRESETS[6]["Standard"]))  # open strings, low -> high
    capo: int = 0  # fret
    max_fret: int = MAX_FRET_GUITAR  # the highest fret on the neck (not counted from the capo)
    transpose: int = 0  # semitones every note is moved first (+ up, - down)
    fit_range: bool = False  # then move notes outside the playable range by octaves into it
    # the nodes allowed for notes marked as harmonics (Quantized tab), from the capo
    harmonic_nodes: list[int] = field(default_factory=lambda: list(DEFAULT_NODES))
    fretted_harmonics: bool = True  # notes marked as harmonics may also be fretted harmonics

    def fit_pitches(self) -> tuple[int, int]:
        """(lowest, highest) pitch notes are fitted into: the lowest open string .. the highest string at
        the max fret (at least an octave apart). Raises ValueError on a bad tuning."""
        pitches = self.open_pitches()
        low = min(pitches)
        high = max(pitches) + max(0, self.max_fret - self.capo)
        return low, max(high, low + 11)

    def open_pitches(self) -> list[int]:
        """MIDI pitch of each open string with the capo, low -> high. Raises ValueError on a bad tuning."""
        if len(self.tuning) != self.strings:
            raise ValueError(f"The tuning has {len(self.tuning)} strings, not {self.strings}")
        return [parse_note(name) + self.capo for name in self.tuning]

    def usable_frets(self) -> int:
        """Frets above the capo."""
        return self.max_fret - self.capo


@dataclass
class FrettingPreferences:
    """How a region's notes are put on the strings. The field defaults are the defaults."""

    avoid_moving: float = field(
        default=50.0,
        metadata=ui(
            "Avoid moving the hand",
            min=0,
            max=100,
            step=5,
            help=(
                "How much moving the hand along the neck is avoided. Higher: stays in one position longer, "
                "using more strings and stretches. Lower: moves more freely to play notes in easier ways. "
                "Fast moves always cost more than moves with time for them."
            ),
        ),
    )
    prefer_low: float = field(
        default=50.0,
        metadata=ui(
            "Prefer open strings / low positions",
            min=0,
            max=100,
            step=5,
            help=(
                "How much open strings and the low frets are preferred. Higher: stays near the nut. "
                "Lower: higher positions are fine too (often for a warmer sound or fewer jumps)."
            ),
        ),
    )
    max_stretch: float = field(
        default=4.0,
        metadata=ui(
            "Max stretch (frets)",
            min=2,
            max=7,
            step=0.5,
            help=(
                "The widest the hand may reach, from the index finger to the highest note, counted at the "
                "5th fret (4 = frets 5 to 9). Lower on the neck the frets are wider, so it covers fewer "
                "frets there, and more higher up. One finger per fret (3 frets above the index finger) "
                "never counts as a stretch."
            ),
        ),
    )
    use_legato: float = field(
        default=50.0,
        metadata=ui(
            "Use legato",
            min=0,
            max=100,
            step=5,
            help=(
                "Hammer-ons and pull-offs between two single notes in a row on one string (the first ringing "
                "up to the second), and slides of a shape of 2+ fretted notes moving along the neck together. "
                "0: every note picked. Higher: used more, also for slower notes (at 50 for notes up to 0.25 s "
                "apart, at 100 up to 0.5 s), and fingerings that allow them are preferred."
            ),
        ),
    )
    let_ring: float = field(
        default=50.0,
        metadata=ui(
            "Let notes ring",
            min=0,
            max=100,
            step=5,
            help=(
                "How much notes that should still ring are kept ringing: not playing another note on their "
                "string, and not moving the hand off a fretted one. Higher: bass notes and chords ring "
                "longer. Lower: notes may be cut short more often."
            ),
        ),
    )
