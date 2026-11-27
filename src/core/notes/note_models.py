"""The note models a track's notes can be calculated with. Each one has its own raw output (saved in
notes/raw.npz, with the model's id), its own per-region settings (Region.settings[settings_key]) and its
own step from raw output to notes. Everything after that (merge, cleanup, notes.json) is shared.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from core.models.note import Note
from core.notes import gaps, raw
from core.notes.create import create_notes
from core.notes.settings import GAPS_SETTINGS_KEY, NOTES_SETTINGS_KEY, GapsNoteSettings, NoteSettings

BASIC_PITCH = "basic_pitch"
GAPS = "gaps"


@dataclass(frozen=True)
class NoteModel:
    id: str
    name: str
    description: str  # one or two sentences: what it is good at
    settings_key: str  # Region.settings[settings_key]
    settings: type  # settings dataclass (defaults + ui metadata)
    compute: Callable[..., Any]  # (samples, sample_rate, *, on_progress, should_cancel) -> raw
    save: Callable[[Any, Path], None]
    load: Callable[[Path], Any]
    create: Callable[[Any, Any, float, float], list[Note]]  # (raw, settings, start_sec, end_sec) -> notes


NOTE_MODELS: dict[str, NoteModel] = {
    GAPS: NoteModel(
        id=GAPS,
        name="GAPS guitar model",
        description=(
            "Trained on classical guitar. Much more accurate on solo guitar: finds fast and repeated notes "
            "and fewer overtone blips, and gives each note a real loudness. Runs on the GPU if there is one."
        ),
        settings_key=GAPS_SETTINGS_KEY,
        settings=GapsNoteSettings,
        compute=gaps.compute_gaps_raw,
        save=gaps.save_gaps_raw,
        load=gaps.load_gaps_raw,
        create=gaps.create_gaps_notes,
    ),
    BASIC_PITCH: NoteModel(
        id=BASIC_PITCH,
        name="Basic Pitch",
        description=(
            "Spotify's small general model for any instrument. Fast, but on guitar it misses fast notes, "
            "merges repeated ones and picks up overtones."
        ),
        settings_key=NOTES_SETTINGS_KEY,
        settings=NoteSettings,
        compute=raw.compute_raw,
        save=raw.save_raw,
        load=raw.load_raw,
        create=create_notes,
    ),
}

DEFAULT_MODEL = GAPS  # suggested when a track has no notes yet


def raw_model_id(file: Path) -> str:
    """Which model made a raw file (files from before models could be chosen are Basic Pitch)."""
    with np.load(file) as data:
        return str(data["model"]) if "model" in data.files else BASIC_PITCH
