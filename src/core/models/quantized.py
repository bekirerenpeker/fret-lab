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
    stroke: str | None = None  # "down" / "up" for a strum's notes (stroke directions on), else None
    stroke_sure: bool = False  # the direction came from the audio (not the pendulum rule)
    harmonic: bool = False  # marked as played as a natural harmonic (quantize_harmonics.json)
    hidden: bool = False  # hidden by hand (quantize_hidden.json): left out of the later steps when hiding is on


@dataclass
class QuantizedBar:
    number: int
    beats: int  # beats in this bar
    error: float = 0.0  # average distance (in beats) its note starts were moved
    free: bool = False  # some of its notes are in free time (not snapped)
    merged: int = 0  # notes that became one with another of the same pitch (snapped onto the same spot)


ALL_PART = "all"  # the one part of a track that isn't split


@dataclass
class PartNotes:
    """Bars + notes: what quantizing gives, and what the later steps (sheet music, fretting, tab) work on,
    for one part."""

    bars: list[QuantizedBar] = field(default_factory=list)  # in order, every bar from the first to the last note
    notes: list[QuantizedNote] = field(default_factory=list)  # sorted by bar, beat, pitch


@dataclass
class QuantizedPart:
    """Some of a track's quantized notes (rhythm, lead, ...), worked on like a separate guitar."""

    id: str  # stable, from the splitter: "all", "rhythm", "lead", ... (used in file names)
    name: str  # shown: "All notes", "Rhythm", "Lead"
    enabled: bool = True  # copied in from the switches (quantize_parts.json)
    notes: list[QuantizedNote] = field(default_factory=list)  # sorted by bar, beat, pitch


@dataclass
class Quantized:
    bars: list[QuantizedBar] = field(default_factory=list)  # shared by every part (so the parts line up)
    parts: list[QuantizedPart] = field(default_factory=list)  # in the splitter's order; at least one
    fingerprint: str = ""  # of the inputs (notes, rhythm, settings), to tell when it is out of date


def part_view(quantized: Quantized, part_id: str) -> PartNotes | None:
    """The bars + that one part's notes, or None if there's no such part."""
    for part in quantized.parts:
        if part.id == part_id:
            return PartNotes(quantized.bars, part.notes)
    return None
