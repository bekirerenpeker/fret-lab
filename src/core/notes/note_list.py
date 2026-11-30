"""Raw output of the models that write notes themselves (MT3 family, MuScriptor): the note list as the model
wrote it, each note with its instrument. A region keeps the notes starting inside it that pass its filters.
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from core.models.note import Note
from core.notes.instruments import DRUMS, family_of
from core.notes.settings import NoteListSettings


@dataclass
class NoteListRaw:
    start: np.ndarray  # (notes,) seconds
    end: np.ndarray  # (notes,) seconds
    pitch: np.ndarray  # (notes,) MIDI number (drums: the drum sound's number)
    velocity: np.ndarray  # (notes,) 0..1
    instrument: np.ndarray  # (notes,) index into instruments
    instruments: list[str] = field(default_factory=list)


def from_notes(notes: list[tuple[float, float, int, float, str]]) -> NoteListRaw:
    """(start, end, pitch, velocity 0..1, instrument name) per note -> NoteListRaw."""
    names = sorted({n[4] for n in notes})
    index = {name: i for i, name in enumerate(names)}
    return NoteListRaw(
        start=np.array([n[0] for n in notes], np.float64),
        end=np.array([n[1] for n in notes], np.float64),
        pitch=np.array([n[2] for n in notes], np.int16),
        velocity=np.array([n[3] for n in notes], np.float32),
        instrument=np.array([index[n[4]] for n in notes], np.int16),
        instruments=names,
    )


def save_note_list(raw: NoteListRaw, file: Path, model_id: str) -> None:
    tmp = file.with_name(file.name + ".tmp")
    with open(tmp, "wb") as f:
        np.savez_compressed(
            f,
            model=np.array(model_id),
            start=raw.start,
            end=raw.end,
            pitch=raw.pitch,
            velocity=raw.velocity,
            instrument=raw.instrument,
            instruments=np.array(raw.instruments, dtype=str),
        )
    tmp.replace(file)


def load_note_list(file: Path) -> NoteListRaw:
    with np.load(file) as data:
        return NoteListRaw(
            start=data["start"],
            end=data["end"],
            pitch=data["pitch"],
            velocity=data["velocity"],
            instrument=data["instrument"],
            instruments=[str(name) for name in data["instruments"]],
        )


def create_list_notes(raw: NoteListRaw, settings: NoteListSettings, start_sec: float, end_sec: float) -> list[Note]:
    """The notes starting in start_sec..end_sec that are long enough and inside the pitch range (drums: any
    pitch, theirs are drum sounds, not notes)."""
    lo = 69 + 12 * np.log2(settings.min_freq_hz / 440)
    hi = 69 + 12 * np.log2(settings.max_freq_hz / 440)
    drums = np.array([family_of(name) == DRUMS for name in raw.instruments] + [False], bool)[raw.instrument]
    keep = (
        (raw.start >= start_sec)
        & (raw.start < end_sec)
        & (raw.end - raw.start >= settings.min_note_ms / 1000)
        & (drums | ((raw.pitch >= lo) & (raw.pitch <= hi)))
    )
    notes = [
        Note(float(raw.start[i]), float(raw.end[i]), int(raw.pitch[i]), round(float(raw.velocity[i]), 3),
             instrument=raw.instruments[raw.instrument[i]])
        for i in np.flatnonzero(keep)
    ]  # fmt: skip
    notes.sort(key=lambda note: (note.start_sec, note.pitch))
    return notes
