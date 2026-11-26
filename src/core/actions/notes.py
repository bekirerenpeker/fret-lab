from pathlib import Path

import orjson
import soundfile as sf

from core.actions.region import get_regions, save_regions
from core.actions.track import get_track_audio_file, get_track_folder, load_track_metadata
from core.constants import (
    NOTES_MERGED_FILENAME,
    TRACK_NOTES_CLEANUP_FILENAME,
    NOTES_RAW_FILENAME,
    NOTES_REGIONS_FOLDER_NAME,
    TRACK_NOTES_FOLDER_NAME,
)
from core.models.note import Note
from core.models.region import Region
from core.notes.cleanup import CleanupConfig, apply_cleanup
from core.notes.create import create_notes
from core.notes.merge import merge_notes
from core.notes.raw import CancelFn, ProgressFn, RawNotes, compute_raw, load_raw, save_raw
from core.notes.settings import NOTES_SETTINGS_KEY, NoteSettings
from core.serialize import class_from_dict, dict_from_class


def get_notes_folder(project_folder: str, track_id: str) -> Path:
    """<project>/tracks/<id>/notes"""
    return get_track_folder(project_folder, track_id) / TRACK_NOTES_FOLDER_NAME


def calculate_raw(
    project_folder: str,
    track_id: str,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> Path:
    """Run Basic Pitch on the track and save notes/raw.npz (replacing an old one). Returns its path.

    The old file stays as it was if this fails or is cancelled (raises RawCancelled).
    """
    track = load_track_metadata(project_folder, track_id)
    samples, sample_rate = sf.read(get_track_audio_file(project_folder, track), dtype="float32", always_2d=True)
    raw = compute_raw(samples, sample_rate, on_progress=on_progress, should_cancel=should_cancel)
    folder = get_notes_folder(project_folder, track_id)
    folder.mkdir(exist_ok=True)
    raw_file = folder / NOTES_RAW_FILENAME
    save_raw(raw, raw_file)
    return raw_file


# the last loaded raw file, so changing one region's settings doesn't read the whole file again
_raw_cache: tuple[Path, int, RawNotes] | None = None


def _load_raw_cached(raw_file: Path) -> RawNotes:
    global _raw_cache
    mtime = raw_file.stat().st_mtime_ns
    if _raw_cache is None or _raw_cache[0] != raw_file or _raw_cache[1] != mtime:
        _raw_cache = (raw_file, mtime, load_raw(raw_file))
    return _raw_cache[2]


def has_raw(project_folder: str, track_id: str) -> bool:
    """True once "Calculate notes" was run for the track."""
    return (get_notes_folder(project_folder, track_id) / NOTES_RAW_FILENAME).is_file()


def region_note_settings(region: Region) -> NoteSettings:
    """The region's note settings (defaults for anything not set)."""
    return class_from_dict(NoteSettings, region.settings.get(NOTES_SETTINGS_KEY, {}))


def _region_key(region: Region, raw_mtime: int) -> dict:
    """Everything a region's notes depend on: if this changes, they are calculated again."""
    return {
        "settings": dict_from_class(region_note_settings(region)),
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


def update_notes(project_folder: str, track_id: str) -> list[Note] | None:
    """Bring the track's notes up to date and return the final notes (None if there's no raw output yet).

    Regions whose settings, start / end or raw output changed are calculated again (notes/regions/<guid>.json);
    the others are read from their file. Files of deleted regions are removed. Then the regions are merged,
    the cleanup filters run, and the result is saved to notes.json.
    """
    folder = get_notes_folder(project_folder, track_id)
    raw_file = folder / NOTES_RAW_FILENAME
    if not raw_file.is_file():
        return None
    raw_mtime = raw_file.stat().st_mtime_ns
    regions = get_regions(load_track_metadata(project_folder, track_id), project_folder)

    regions_folder = folder / NOTES_REGIONS_FOLDER_NAME
    regions_folder.mkdir(exist_ok=True)
    region_notes: dict[str, list[Note]] = {}
    for region in regions:
        key = _region_key(region, raw_mtime)
        file = regions_folder / f"{region.guid}.json"
        if file.is_file():
            saved = orjson.loads(file.read_bytes())
            if saved["key"] == key:
                region_notes[region.guid] = [class_from_dict(Note, n) for n in saved["notes"]]
                continue
        notes = create_notes(_load_raw_cached(raw_file), region_note_settings(region), region.start_sec, region.end_sec)
        file.write_bytes(orjson.dumps({"key": key, "notes": notes}))
        region_notes[region.guid] = notes

    guids = {r.guid for r in regions}
    for file in regions_folder.glob("*.json"):
        if file.stem not in guids:
            file.unlink()

    notes = apply_cleanup(merge_notes(region_notes, regions), load_cleanup(project_folder, track_id))
    (folder / NOTES_MERGED_FILENAME).write_bytes(orjson.dumps(notes))
    return notes


def load_notes(project_folder: str, track_id: str) -> list[Note] | None:
    """The final notes as last saved (notes.json), or None if there are none yet."""
    file = get_notes_folder(project_folder, track_id) / NOTES_MERGED_FILENAME
    if not file.is_file():
        return None
    return [class_from_dict(Note, n) for n in orjson.loads(file.read_bytes())]


def set_region_note_settings(project_folder: str, track_id: str, region_guid: str, settings: dict) -> None:
    """Save one region's note settings to regions.json (read fresh, so other changes are kept)."""
    track = load_track_metadata(project_folder, track_id)
    regions = get_regions(track, project_folder)
    for region in regions:
        if region.guid == region_guid:
            region.settings[NOTES_SETTINGS_KEY] = settings
            save_regions(track, project_folder, regions)
            return
    raise ValueError("The region no longer exists")
