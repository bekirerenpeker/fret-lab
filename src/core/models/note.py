from dataclasses import dataclass


@dataclass
class Note:
    start_sec: float
    end_sec: float
    pitch: int  # MIDI number (60 = middle C, 40 = low E string)
    velocity: float  # 0..1, how strongly the model hears it
    region: str | None = None  # guid of the region it came from (only in the merged notes)
