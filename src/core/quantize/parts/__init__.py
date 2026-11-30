"""Splitting a track's quantized notes into parts (rhythm, lead, ...), each worked on like a separate guitar.

A splitter is a black box: the quantized notes in, named parts out. Nothing after it knows which splitter
made the parts. The track's choice of splitter, its settings and the parts switched off are kept in
quantize_parts.json (PartsSetup).
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from core.models.quantized import ALL_PART, PartNotes, QuantizedPart
from core.models.rhythm import Rhythm
from core.notes.instruments import PALETTE
from core.quantize.parts.rhythm_lead import RhythmLeadSettings, split_rhythm_lead

NO_SPLIT = "none"


@dataclass
class PartsSetup:
    splitter: str = NO_SPLIT  # a key of SPLITTERS
    settings: dict = field(default_factory=dict)  # that splitter's settings (only what was set)
    off: list[str] = field(default_factory=list)  # part ids switched off (kept when the parts change)
    strokes: str = "off"  # stroke directions: a key of core.quantize.strokes.STROKE_CHOICES


@dataclass
class Splitter:
    key: str  # saved in quantize_parts.json
    name: str  # shown in the picker
    settings: type  # its settings dataclass (ui() metadata, shown with settings_form)
    split: Callable[[PartNotes, Rhythm, object], list[QuantizedPart]]  # (notes, rhythm, settings) -> parts


@dataclass
class NoSplitSettings:
    pass


def _no_split(quantized: PartNotes, rhythm: Rhythm, settings: object) -> list[QuantizedPart]:
    return [QuantizedPart(ALL_PART, "All notes", notes=quantized.notes)]


SPLITTERS: dict[str, Splitter] = {
    NO_SPLIT: Splitter(NO_SPLIT, "None", NoSplitSettings, _no_split),
    "rhythm_lead": Splitter("rhythm_lead", "Rhythm + lead", RhythmLeadSettings, split_rhythm_lead),
}


def part_color(index: int) -> str:
    """The colour of the index-th part (in the splitter's order)."""
    return PALETTE[index % len(PALETTE)]
