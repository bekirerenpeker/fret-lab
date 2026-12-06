from dataclasses import dataclass, field
from fractions import Fraction

from core.fretting.settings import FrettingSetup

LEFT_OUT_RANGE = "out of range"  # below the lowest open string or above the max fret
LEFT_OUT_FIT = "didn't fit"  # too many notes at once / too far apart for the hand


@dataclass
class FrettedNote:
    bar: int
    beat: Fraction  # in the bar, beats
    length: Fraction  # beats, as the score writes it
    ring: Fraction  # beats it really rings (from its quantized note)
    pitch: int  # MIDI, as it sounds
    velocity: float
    region: str | None
    voice: str  # "melody" / "bass"
    string: int  # 1 = highest, as in tab
    fret: int  # counted from the capo, as written in tab (0 = open / the capo)
    stroke: str | None = None  # "down" / "up": its quantized note's stroke direction
    stroke_sure: bool = False  # ... from the audio (not the pendulum rule)
    harmonic: int | None = None  # a natural harmonic at this node (= fret, from the capo); None = a normal note
    artificial: bool = False  # a fretted harmonic: fret pressed (an octave below pitch), touched 12 frets above
    legato: str | None = None  # reached from the note before on its string: "h" hammer-on, "p" pull-off, "s" slide


@dataclass
class LeftOutNote:
    bar: int
    beat: Fraction
    length: Fraction
    ring: Fraction
    pitch: int
    velocity: float
    region: str | None
    voice: str
    reason: str  # LEFT_OUT_RANGE / LEFT_OUT_FIT


@dataclass
class HandPosition:
    """Where the hand is at a step (a spot where notes start)."""

    bar: int
    beat: Fraction
    position: int  # the index finger's fret, counted from the capo
    reach: int  # the highest fret it covers there (without moving), counted from the capo
    fretted: bool  # False: only open strings (the hand can be anywhere; this is where it waits)
    # the shape it holds, whole from the first step of its stretch (strings 1 = highest, frets from the capo);
    # empty in frettings from before these
    barre: list[int] = field(default_factory=list)  # [fret, 1, last string]: the index finger from the top
    partials: list[list[int]] = field(default_factory=list)  # [[fret, from, to], ...]: one finger, adjacent strings
    held: list[list[int]] = field(default_factory=list)  # [[string, fret], ...]: every string the shape presses
    fingers: list[list[int]] = field(default_factory=list)  # [[finger 1-4, fret, from string, to string], ...]


@dataclass
class FretBar:
    number: int
    left_out: int = 0
    stretches: int = 0  # steps with a big stretch
    jumps: int = 0  # big moves with little time


@dataclass
class Fretting:
    setup: FrettingSetup = field(default_factory=FrettingSetup)
    notation: dict = field(default_factory=dict)  # the SheetMusicSettings whose notes were used
    preferences: dict[str, dict] = field(default_factory=dict)  # region guid -> FrettingPreferences used
    fingerprint: str = ""  # of the inputs, to tell when it is out of date
    moved: int = 0  # notes moved by octaves to fit the range (setup.fit_range)
    merged: int = 0  # notes dropped because moving them landed them on a note already there (octave doubles)
    harmonics: int = 0  # notes played as natural harmonics (marked in the Quantized tab)
    artificial_harmonics: int = 0  # notes played as fretted harmonics (setup.fretted_harmonics)
    notes: list[FrettedNote] = field(default_factory=list)  # sorted by bar, beat, string (highest first)
    left_out: list[LeftOutNote] = field(default_factory=list)
    hand: list[HandPosition] = field(default_factory=list)
    bars: list[FretBar] = field(default_factory=list)
