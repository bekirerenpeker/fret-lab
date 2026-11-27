from dataclasses import dataclass, field
from fractions import Fraction


@dataclass
class QuantizedNote:
    bar: int  # bar number (1 = the rhythm's first downbeat; bars before it are 0, -1, ...)
    beat: Fraction  # where it starts inside the bar, in beats from the bar's start (3/2 = 1.5 beats in)
    length: Fraction  # in beats; may run past the bar line
    pitch: int  # MIDI number
    velocity: float  # 0..1
    region: str | None = None  # guid of the region whose settings placed it


@dataclass
class QuantizedBar:
    number: int
    beats: int  # beats in this bar
    error: float = 0.0  # average distance (in beats) its note starts were moved
    free: bool = False  # some of its notes are in free time (not snapped)
    merged: int = 0  # notes that became one with another of the same pitch (snapped onto the same spot)


@dataclass
class Quantized:
    bars: list[QuantizedBar] = field(default_factory=list)  # in order, every bar from the first to the last note
    notes: list[QuantizedNote] = field(default_factory=list)  # sorted by bar, beat, pitch
