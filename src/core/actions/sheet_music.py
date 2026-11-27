import os
from pathlib import Path

import numpy as np
import orjson

from core.actions.quantize import load_quantized, region_quantize_settings
from core.actions.region import get_regions
from core.actions.rhythm import load_rhythm
from core.actions.track import get_track_folder, load_track_metadata
from core.constants import TRACK_SHEET_MUSIC_FILENAME, TRACK_SHEET_MUSIC_SETTINGS_FILENAME
from core.models.rhythm import Rhythm
from core.serialize import class_from_dict, dict_from_class
from core.sheet_music.settings import SheetMusicSettings


def sheet_music_file(project_folder: str, track_id: str) -> Path:
    return get_track_folder(project_folder, track_id) / TRACK_SHEET_MUSIC_FILENAME


def _settings_file(project_folder: str, track_id: str) -> Path:
    return get_track_folder(project_folder, track_id) / TRACK_SHEET_MUSIC_SETTINGS_FILENAME


def has_sheet_music(project_folder: str, track_id: str) -> bool:
    return sheet_music_file(project_folder, track_id).is_file()


def load_sheet_music_settings(project_folder: str, track_id: str) -> SheetMusicSettings:
    """The settings the score was last generated with (defaults if it never was)."""
    file = _settings_file(project_folder, track_id)
    if not file.is_file():
        return SheetMusicSettings()
    return class_from_dict(SheetMusicSettings, orjson.loads(file.read_bytes()).get("settings", {}))


def median_tempo(rhythm: Rhythm) -> float | None:
    """The rhythm's typical tempo (BPM): from the median beat spacing. None under 2 beats."""
    if len(rhythm.beats) < 2:
        return None
    return float(60 / np.median(np.diff(rhythm.beats)))


def generate_sheet_music(project_folder: str, track_id: str, settings: SheetMusicSettings) -> Path:
    """Write the score of the track's quantized notes to sheet_music.musicxml (and the settings used to
    sheet_music.json). Raises ValueError if there are no quantized notes."""
    from music21.musicxml.m21ToXml import GeneralObjectExporter  # slow import: only when generating

    from core.sheet_music.notation import build_score

    quantized = load_quantized(project_folder, track_id)
    rhythm = load_rhythm(project_folder, track_id)
    if quantized is None or rhythm is None:
        raise ValueError("The track has no quantized notes yet")
    track = load_track_metadata(project_folder, track_id)
    free_regions = {
        region.guid
        for region in get_regions(track, project_folder)
        if region_quantize_settings(region).free_time
    }
    score = build_score(
        quantized,
        settings,
        bpm=median_tempo(rhythm),
        title=settings.title.strip() or track.name,
        free_regions=free_regions,
    )
    xml = GeneralObjectExporter(score).parse()

    file = sheet_music_file(project_folder, track_id)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(xml)
    os.replace(tmp, file)
    settings_file = _settings_file(project_folder, track_id)
    tmp = settings_file.with_suffix(".tmp")
    tmp.write_bytes(orjson.dumps({"settings": dict_from_class(settings)}, option=orjson.OPT_INDENT_2))
    os.replace(tmp, settings_file)
    return file
