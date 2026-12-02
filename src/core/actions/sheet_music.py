import os
from pathlib import Path

import numpy as np
import orjson

from core.actions.parts import part_folder, part_hash
from core.actions.quantize import load_part, refresh_quantized, region_quantize_settings
from core.actions.region import get_regions
from core.actions.rhythm import load_rhythm
from core.actions.track import get_track_folder, load_track_metadata
from core.constants import (
    TRACK_RHYTHM_FILENAME,
    TRACK_SHEET_MUSIC_FILENAME,
    TRACK_SHEET_MUSIC_SETTINGS_FILENAME,
)
from core.fingerprint import fingerprint
from core.models.rhythm import Rhythm
from core.serialize import class_from_dict, dict_from_class
from core.sheet_music.settings import SheetMusicSettings


def sheet_music_file(project_folder: str, track_id: str, part_id: str) -> Path:
    return part_folder(project_folder, track_id, part_id) / TRACK_SHEET_MUSIC_FILENAME


def _settings_file(project_folder: str, track_id: str, part_id: str) -> Path:
    return part_folder(project_folder, track_id, part_id) / TRACK_SHEET_MUSIC_SETTINGS_FILENAME


def has_sheet_music(project_folder: str, track_id: str, part_id: str) -> bool:
    return sheet_music_file(project_folder, track_id, part_id).is_file()


def load_sheet_music_settings(project_folder: str, track_id: str, part_id: str) -> SheetMusicSettings:
    """The settings the part's score was last generated with (defaults if it never was)."""
    file = _settings_file(project_folder, track_id, part_id)
    if not file.is_file():
        return SheetMusicSettings()
    return class_from_dict(SheetMusicSettings, orjson.loads(file.read_bytes()).get("settings", {}))


def _inputs_fingerprint(project_folder: str, track_id: str, part_id: str, settings: SheetMusicSettings) -> str:
    """What the score is made from: the part's quantized notes, the rhythm (tempo), the settings, the title
    (the track's name when the settings leave it empty) and which regions are in free time."""
    folder = get_track_folder(project_folder, track_id)
    track = load_track_metadata(project_folder, track_id)
    return fingerprint(
        [folder / TRACK_RHYTHM_FILENAME],
        {
            "part": part_hash(project_folder, track_id, part_id),
            "settings": dict_from_class(settings),
            "title": settings.title.strip() or track.name,
            "free_regions": sorted(_free_regions(project_folder, track_id)),
        },
    )


def _free_regions(project_folder: str, track_id: str) -> set[str]:
    track = load_track_metadata(project_folder, track_id)
    return {
        region.guid
        for region in get_regions(track, project_folder)
        if region_quantize_settings(region).free_time
    }


def sheet_music_out_of_date(project_folder: str, track_id: str, part_id: str) -> bool:
    """The part's score's inputs changed since it was generated (also True for a score saved without a
    fingerprint, from before there were any). False when there is no score."""
    if not has_sheet_music(project_folder, track_id, part_id):
        return False
    file = _settings_file(project_folder, track_id, part_id)
    saved = orjson.loads(file.read_bytes()) if file.is_file() else {}
    stored = saved.get("fingerprint")
    if not stored:
        return True
    settings = class_from_dict(SheetMusicSettings, saved.get("settings", {}))
    return stored != _inputs_fingerprint(project_folder, track_id, part_id, settings)


def median_tempo(rhythm: Rhythm) -> float | None:
    """The rhythm's typical tempo (BPM): from the median beat spacing. None under 2 beats."""
    if len(rhythm.beats) < 2:
        return None
    return float(60 / np.median(np.diff(rhythm.beats)))


def generate_sheet_music(project_folder: str, track_id: str, settings: SheetMusicSettings, part_id: str) -> Path:
    """Write the score of one part's quantized notes to its sheet_music.musicxml (and the settings used to
    sheet_music.json). Raises ValueError if there are no quantized notes."""
    from music21.musicxml.m21ToXml import GeneralObjectExporter  # slow import: only when generating

    from core.sheet_music.notation import build_score

    refresh_quantized(project_folder, track_id)
    quantized = load_part(project_folder, track_id, part_id)
    rhythm = load_rhythm(project_folder, track_id)
    if quantized is None or rhythm is None:
        raise ValueError("The track has no quantized notes yet")
    track = load_track_metadata(project_folder, track_id)
    free_regions = _free_regions(project_folder, track_id)
    stamp = _inputs_fingerprint(project_folder, track_id, part_id, settings)  # of the inputs as read here
    score = build_score(
        quantized,
        settings,
        bpm=median_tempo(rhythm),
        title=settings.title.strip() or track.name,
        free_regions=free_regions,
    )
    xml = GeneralObjectExporter(score).parse()

    file = sheet_music_file(project_folder, track_id, part_id)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(xml)
    os.replace(tmp, file)
    settings_file = _settings_file(project_folder, track_id, part_id)
    tmp = settings_file.with_suffix(".tmp")
    saved = {"settings": dict_from_class(settings), "fingerprint": stamp}
    tmp.write_bytes(orjson.dumps(saved, option=orjson.OPT_INDENT_2))
    os.replace(tmp, settings_file)
    return file
