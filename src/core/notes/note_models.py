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
from core.model_store import catalog
from core.model_store.store import is_installed
from core.notes import crepe, gaps, hft, kong, mt3, muscriptor, note_list, raw
from core.notes.create import create_notes
from core.notes.settings import (
    CREPE_SETTINGS_KEY,
    GAPS_SETTINGS_KEY,
    HFT_SETTINGS_KEY,
    KONG_SETTINGS_KEY,
    NOTES_SETTINGS_KEY,
    CrepeGenerationSettings,
    CrepeNoteSettings,
    GapsNoteSettings,
    HftNoteSettings,
    KongNoteSettings,
    MuscriptorGenerationSettings,
    NoteListSettings,
    NoteSettings,
)

BASIC_PITCH = "basic_pitch"
GAPS = "gaps"
KONG = "kong"
HFT = "hft"
TORCHCREPE = "torchcrepe"
MR_MT3 = catalog.MR_MT3
MT3_PYTORCH = catalog.MT3_PYTORCH
YOURMT3 = catalog.YOURMT3
MUSCRIPTOR = "muscriptor"


@dataclass(frozen=True)
class NoteModel:
    id: str
    name: str
    description: str  # one or two sentences: what it is good at
    instrument: str  # the name its notes get when it doesn't name instruments itself
    catalog_id: str  # its entry in the Models manager (its card in the picker)
    settings_key: str  # Region.settings[settings_key]
    settings: type  # settings dataclass (defaults + ui metadata)
    compute: Callable[..., Any]  # (samples, sample_rate, *, on_progress, should_cancel) -> raw
    save: Callable[[Any, Path], None]
    load: Callable[[Path], Any]
    create: Callable[[Any, Any, float, float], list[Note]]  # (raw, settings, start_sec, end_sec) -> notes
    # how it runs (the "Calculate notes" dialog), passed to compute as settings=; None = nothing to set
    generation: type | None = None
    # more entries in the Models manager that make it usable (MuScriptor: one per size); any one is enough
    other_catalog_ids: tuple[str, ...] = ()

    def is_installed(self) -> bool:
        return any(is_installed(i) for i in (self.catalog_id, *self.other_catalog_ids))


NOTE_MODELS: dict[str, NoteModel] = {
    GAPS: NoteModel(
        id=GAPS,
        name="GAPS guitar model",
        description=(
            "Trained on classical guitar. Much more accurate on solo guitar: finds fast and repeated notes "
            "and fewer overtone blips, and gives each note a real loudness. Runs on the GPU if there is one."
        ),
        instrument="Guitar",
        catalog_id=catalog.GAPS,
        settings_key=GAPS_SETTINGS_KEY,
        settings=GapsNoteSettings,
        compute=gaps.compute_gaps_raw,
        save=gaps.save_gaps_raw,
        load=gaps.load_gaps_raw,
        create=gaps.create_gaps_notes,
    ),
    KONG: NoteModel(
        id=KONG,
        name="Kong piano model",
        description=(
            "High-resolution piano transcription (Kong et al.): exact note starts and ends and a real loudness "
            "per note. For piano recordings; on guitar it works, but less well than GAPS."
        ),
        instrument="Piano",
        catalog_id=catalog.KONG,
        settings_key=KONG_SETTINGS_KEY,
        settings=KongNoteSettings,
        compute=kong.compute_kong_raw,
        save=kong.save_kong_raw,
        load=gaps.load_gaps_raw,
        create=gaps.create_gaps_notes,
    ),
    HFT: NoteModel(
        id=HFT,
        name="hFT-Transformer piano model",
        description=(
            "Sony's piano transcription (2023), among the most accurate on piano recordings, with a real "
            "loudness per note. For piano; on other instruments it guesses."
        ),
        instrument="Piano",
        catalog_id=catalog.HFT,
        settings_key=HFT_SETTINGS_KEY,
        settings=HftNoteSettings,
        compute=hft.compute_hft_raw,
        save=hft.save_hft_raw,
        load=gaps.load_gaps_raw,
        create=hft.create_hft_notes,
    ),
    TORCHCREPE: NoteModel(
        id=TORCHCREPE,
        name="CREPE melody",
        description=(
            "Follows ONE melody line very precisely (a voice, a solo instrument, a single-note guitar line), "
            "including slides and vibrato. Chords come out as one note at a time at most."
        ),
        instrument="Melody",
        catalog_id=catalog.TORCHCREPE,
        settings_key=CREPE_SETTINGS_KEY,
        settings=CrepeNoteSettings,
        compute=crepe.compute_crepe_raw,
        save=crepe.save_crepe_raw,
        load=crepe.load_crepe_raw,
        create=crepe.create_crepe_notes,
        generation=CrepeGenerationSettings,
    ),
    **{
        key: NoteModel(
            id=key,
            name=name,
            description=description,
            instrument="Notes",  # the notes name their own instruments
            catalog_id=key,
            settings_key=f"notes_{key}",
            settings=NoteListSettings,
            compute=mt3.computer(key),
            save=lambda raw, file, key=key: note_list.save_note_list(raw, file, key),
            load=note_list.load_note_list,
            create=note_list.create_list_notes,
        )
        for key, name, description in [
            (
                YOURMT3,
                "YourMT3+",
                "Multi-instrument model for full mixes: writes the notes of every instrument it hears, with "
                "the instrument's name (switch instruments on / off in the Notes tab). The newest and "
                "strongest of the MT3 family; also hears singing.",
            ),
            (
                MT3_PYTORCH,
                "MT3 (PyTorch)",
                "Google's multi-instrument model for full mixes: the notes of every instrument it hears, "
                "with the instrument's name.",
            ),
            (
                MR_MT3,
                "MR-MT3",
                "A faster MT3 variant for full mixes (the same weights, a leaner decoder): the notes of "
                "every instrument with its name.",
            ),
        ]
    },
    MUSCRIPTOR: NoteModel(
        id=MUSCRIPTOR,
        name="MuScriptor",
        description=(
            "The newest multi-instrument model (2026) for full mixes: writes the notes of every instrument it "
            "hears, with its name. Can be limited to the instruments you expect, so nothing is mislabelled."
        ),
        instrument="Notes",  # the notes name their own instruments
        catalog_id=catalog.MUSCRIPTOR["medium"],
        other_catalog_ids=(catalog.MUSCRIPTOR["small"], catalog.MUSCRIPTOR["large"]),
        settings_key="notes_muscriptor",
        settings=NoteListSettings,
        compute=muscriptor.compute_muscriptor_raw,
        save=lambda raw, file: note_list.save_note_list(raw, file, MUSCRIPTOR),
        load=note_list.load_note_list,
        create=note_list.create_list_notes,
        generation=MuscriptorGenerationSettings,
    ),
    BASIC_PITCH: NoteModel(
        id=BASIC_PITCH,
        name="Basic Pitch",
        description=(
            "Spotify's small general model for any instrument. Fast, but on guitar it misses fast notes, "
            "merges repeated ones and picks up overtones."
        ),
        instrument="Notes",
        catalog_id=catalog.BASIC_PITCH,
        settings_key=NOTES_SETTINGS_KEY,
        settings=NoteSettings,
        compute=raw.compute_raw,
        save=raw.save_raw,
        load=raw.load_raw,
        create=create_notes,
    ),
}

DEFAULT_MODEL = GAPS  # suggested when a track has no notes yet (if installed)


def installed_models() -> list[NoteModel]:
    """The models that can run now (their files are downloaded)."""
    return [m for m in NOTE_MODELS.values() if m.is_installed()]


def raw_model_id(file: Path) -> str:
    """Which model made a raw file (files from before models could be chosen are Basic Pitch)."""
    with np.load(file) as data:
        return str(data["model"]) if "model" in data.files else BASIC_PITCH
