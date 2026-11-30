from dataclasses import dataclass, field


@dataclass
class Note:
    start_sec: float
    end_sec: float
    pitch: int  # MIDI number (60 = middle C, 40 = low E string)
    velocity: float  # 0..1, how strongly the model hears it
    region: str | None = None  # guid of the region it came from (only in the merged notes)
    instrument: str = ""  # the model's name for it ("" in old files: the model's fixed name)


@dataclass
class Instrument:
    """One instrument found in a track's notes (also when it is switched off)."""

    name: str
    family: str
    count: int  # its notes, before the cleanup filters
    color: str
    on: bool


@dataclass
class TrackNotes:
    """notes/notes.json"""

    instruments: list[Instrument] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)  # only the switched-on instruments' notes
