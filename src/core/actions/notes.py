from pathlib import Path

import orjson
import soundfile as sf

from core.actions.region import get_regions, set_region_settings
from core.actions.track import get_track_audio_file, get_track_folder, load_track_metadata
from core.constants import (
    NOTES_MERGED_FILENAME,
    TRACK_NOTES_CLEANUP_FILENAME,
    TRACK_NOTES_GENERATION_FILENAME,
    NOTES_RAW_FILENAME,
    NOTES_REGIONS_FOLDER_NAME,
    TRACK_NOTES_FOLDER_NAME,
)
from core.models.note import Instrument, Note, TrackNotes
from core.models.region import Region
from core.model_store.store import missing_message
from core.notes.cleanup import CleanupConfig, apply_cleanup
from core.notes.instruments import color_of, family_of, is_on, load_switches
from core.notes.merge import merge_notes
from core.notes.note_models import NOTE_MODELS, NoteModel, raw_model_id
from core.notes.raw import CancelFn, ProgressFn
from core.serialize import class_from_dict, dict_from_class


def get_notes_folder(project_folder: str, track_id: str) -> Path:
    """<project>/tracks/<id>/notes"""
    return get_track_folder(project_folder, track_id) / TRACK_NOTES_FOLDER_NAME


def calculate_raw(
    project_folder: str,
    track_id: str,
    model_id: str,
    generation: dict | None = None,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> Path:
    """Run a note model (NOTE_MODELS) on the track and save notes/raw.npz (replacing an old one, also one
    of the other model). Returns its path. generation: the model's generation settings (missing = defaults),
    saved as its last used ones once it worked.

    The old file stays as it was if this fails or is cancelled (raises RawCancelled).
    """
    model = NOTE_MODELS[model_id]
    if not model.is_installed():
        raise RuntimeError(missing_message(model.catalog_id))
    track = load_track_metadata(project_folder, track_id)
    samples, sample_rate = sf.read(get_track_audio_file(project_folder, track), dtype="float32", always_2d=True)
    extra = {}
    if model.generation is not None:
        extra["settings"] = class_from_dict(model.generation, generation or {})
    raw = model.compute(samples, sample_rate, on_progress=on_progress, should_cancel=should_cancel, **extra)
    folder = get_notes_folder(project_folder, track_id)
    folder.mkdir(exist_ok=True)
    raw_file = folder / NOTES_RAW_FILENAME
    model.save(raw, raw_file)
    if model.generation is not None:
        saved = load_generation(project_folder, track_id)
        saved[model_id] = dict_from_class(extra["settings"])
        file = get_track_folder(project_folder, track_id) / TRACK_NOTES_GENERATION_FILENAME
        file.write_bytes(orjson.dumps(saved, option=orjson.OPT_INDENT_2))
    return raw_file


def load_generation(project_folder: str, track_id: str) -> dict[str, dict]:
    """Per note model id: the generation settings it last ran with on this track (= the notes' ones for the
    model that made the current notes)."""
    file = get_track_folder(project_folder, track_id) / TRACK_NOTES_GENERATION_FILENAME
    return orjson.loads(file.read_bytes()) if file.is_file() else {}


# the last loaded raw file, so changing one region's settings doesn't read the whole file again
_raw_cache: tuple[Path, int, str, object] | None = None


def _load_raw_cached(raw_file: Path) -> tuple[str, object]:
    """(model id, its raw output)"""
    global _raw_cache
    mtime = raw_file.stat().st_mtime_ns
    if _raw_cache is None or _raw_cache[0] != raw_file or _raw_cache[1] != mtime:
        model_id = raw_model_id(raw_file)
        _raw_cache = (raw_file, mtime, model_id, NOTE_MODELS[model_id].load(raw_file))
    return _raw_cache[2], _raw_cache[3]


def has_raw(project_folder: str, track_id: str) -> bool:
    """True once "Calculate notes" was run for the track."""
    return (get_notes_folder(project_folder, track_id) / NOTES_RAW_FILENAME).is_file()


def notes_model(project_folder: str, track_id: str) -> NoteModel | None:
    """The model the track's notes were calculated with, or None before "Calculate notes"."""
    raw_file = get_notes_folder(project_folder, track_id) / NOTES_RAW_FILENAME
    return NOTE_MODELS[raw_model_id(raw_file)] if raw_file.is_file() else None


def region_note_settings(region: Region, model: NoteModel) -> object:
    """The region's settings for this note model (defaults for anything not set)."""
    return class_from_dict(model.settings, region.settings.get(model.settings_key, {}))


def _region_key(region: Region, model: NoteModel, raw_mtime: int) -> dict:
    """Everything a region's notes depend on: if this changes, they are calculated again."""
    return {
        "model": model.id,
        "settings": dict_from_class(region_note_settings(region, model)),
        "start_sec": region.start_sec,
        "end_sec": region.end_sec,
        "raw_mtime_ns": raw_mtime,
    }


def load_cleanup(project_folder: str, track_id: str) -> CleanupConfig:
    """The track's note cleanup settings (notes_cleanup.json); empty = every filter at its defaults (off)."""
    file = get_track_folder(project_folder, track_id) / TRACK_NOTES_CLEANUP_FILENAME
    return orjson.loads(file.read_bytes()) if file.is_file() else {}


def save_cleanup_filter(project_folder: str, track_id: str, filter_id: str, settings: dict) -> None:
    """Save one cleanup filter's settings ({} = back to its defaults)."""
    config = load_cleanup(project_folder, track_id)
    config[filter_id] = settings
    file = get_track_folder(project_folder, track_id) / TRACK_NOTES_CLEANUP_FILENAME
    file.write_bytes(orjson.dumps(config, option=orjson.OPT_INDENT_2))


def update_notes(project_folder: str, track_id: str) -> TrackNotes | None:
    """Bring the track's notes up to date and return them (None if there's no raw output yet).

    Regions whose settings, start / end or raw output changed are calculated again (notes/regions/<guid>.json);
    the others are read from their file. Files of deleted regions are removed. Then the regions are merged,
    the switched-off instruments are left out, the cleanup filters run, and the result is saved to notes.json
    (with the list of every instrument found).
    """
    folder = get_notes_folder(project_folder, track_id)
    raw_file = folder / NOTES_RAW_FILENAME
    if not raw_file.is_file():
        return None
    raw_mtime = raw_file.stat().st_mtime_ns
    model = NOTE_MODELS[raw_model_id(raw_file)]
    regions = get_regions(load_track_metadata(project_folder, track_id), project_folder)

    regions_folder = folder / NOTES_REGIONS_FOLDER_NAME
    regions_folder.mkdir(exist_ok=True)
    region_notes: dict[str, list[Note]] = {}
    for region in regions:
        key = _region_key(region, model, raw_mtime)
        file = regions_folder / f"{region.guid}.json"
        if file.is_file():
            saved = orjson.loads(file.read_bytes())
            if saved["key"] == key:
                region_notes[region.guid] = [class_from_dict(Note, n) for n in saved["notes"]]
                continue
        raw = _load_raw_cached(raw_file)[1]  # only read when a region needs it
        notes = model.create(raw, region_note_settings(region, model), region.start_sec, region.end_sec)
        file.write_bytes(orjson.dumps({"key": key, "notes": notes}))
        region_notes[region.guid] = notes

    guids = {r.guid for r in regions}
    for file in regions_folder.glob("*.json"):
        if file.stem not in guids:
            file.unlink()

    for notes in region_notes.values():
        for note in notes:
            note.instrument = note.instrument or model.instrument  # old files: the model's fixed name

    merged = merge_notes(region_notes, regions)
    counts: dict[str, int] = {}
    for note in merged:
        counts[note.instrument] = counts.get(note.instrument, 0) + 1
    switches = load_switches(project_folder, track_id)
    instruments = [
        Instrument(name, family_of(name), count, color_of(name), is_on(name, switches))
        for name, count in sorted(counts.items())
    ]
    on = {i.name for i in instruments if i.on}
    notes = apply_cleanup([n for n in merged if n.instrument in on], load_cleanup(project_folder, track_id))
    result = TrackNotes(instruments, notes)
    (folder / NOTES_MERGED_FILENAME).write_bytes(orjson.dumps(result))
    return result


def load_notes(project_folder: str, track_id: str) -> list[Note] | None:
    """The final notes as last saved (notes.json: only the switched-on instruments), or None if there are
    none yet."""
    file = get_notes_folder(project_folder, track_id) / NOTES_MERGED_FILENAME
    if not file.is_file():
        return None
    data = orjson.loads(file.read_bytes())
    if isinstance(data, list):  # old file: just the notes
        data = {"notes": data}
    return class_from_dict(TrackNotes, data).notes


def set_region_note_settings(
    project_folder: str, track_id: str, region_guid: str, model: NoteModel, settings: dict
) -> None:
    """Save one region's settings for a note model to regions.json (read fresh, so other changes are kept)."""
    set_region_settings(project_folder, track_id, region_guid, model.settings_key, settings)
