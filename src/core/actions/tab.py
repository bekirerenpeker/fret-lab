import os
from dataclasses import replace
from pathlib import Path

import orjson

from core.actions.fretting import fretting_file, load_fretting
from core.actions.parts import part_folder
from core.actions.quantize import load_part, refresh_quantized
from core.actions.rhythm import load_rhythm
from core.actions.sheet_music import _free_regions, load_sheet_music_settings, median_tempo
from core.actions.track import get_track_folder, load_track_metadata
from core.constants import TRACK_RHYTHM_FILENAME, TRACK_TAB_FILENAME, TRACK_TAB_SETTINGS_FILENAME
from core.fingerprint import fingerprint
from core.serialize import class_from_dict, dict_from_class
from core.sheet_music.settings import SheetMusicSettings
from core.tab.settings import TabSettings


def tab_file(project_folder: str, track_id: str, part_id: str) -> Path:
    return part_folder(project_folder, track_id, part_id) / TRACK_TAB_FILENAME


def _settings_file(project_folder: str, track_id: str, part_id: str) -> Path:
    return part_folder(project_folder, track_id, part_id) / TRACK_TAB_SETTINGS_FILENAME


def has_tab(project_folder: str, track_id: str, part_id: str) -> bool:
    return tab_file(project_folder, track_id, part_id).is_file()


def load_tab_settings(project_folder: str, track_id: str, part_id: str) -> TabSettings:
    """The settings the part's tab was last generated with; the first time, from its sheet music's."""
    file = _settings_file(project_folder, track_id, part_id)
    if not file.is_file():
        return TabSettings.from_sheet_music(load_sheet_music_settings(project_folder, track_id, part_id))
    return class_from_dict(TabSettings, orjson.loads(file.read_bytes()).get("settings", {}))


def _title(project_folder: str, track_id: str, settings: TabSettings) -> str:
    return settings.title.strip() or load_track_metadata(project_folder, track_id).name


def _inputs_fingerprint(project_folder: str, track_id: str, part_id: str, settings: TabSettings) -> str:
    """What the tab is made from: the part's fretting, the rhythm (tempo), the settings and the title (the track's
    name when the settings leave it empty)."""
    folder = get_track_folder(project_folder, track_id)
    return fingerprint(
        [fretting_file(project_folder, track_id, part_id), folder / TRACK_RHYTHM_FILENAME],
        {"settings": dict_from_class(settings), "title": _title(project_folder, track_id, settings)},
    )


def tab_out_of_date(project_folder: str, track_id: str, part_id: str) -> bool:
    """The part's tab's inputs changed since it was generated (also True without a fingerprint). False when
    there is no tab."""
    if not has_tab(project_folder, track_id, part_id):
        return False
    file = _settings_file(project_folder, track_id, part_id)
    saved = orjson.loads(file.read_bytes()) if file.is_file() else {}
    stored = saved.get("fingerprint")
    if not stored:
        return True
    settings = class_from_dict(TabSettings, saved.get("settings", {}))
    return stored != _inputs_fingerprint(project_folder, track_id, part_id, settings)


def generate_tab(project_folder: str, track_id: str, settings: TabSettings, part_id: str) -> Path:
    """Write the tab of one part's fretting to its tab.musicxml (and the settings used to tab.json): the notes
    the fretting placed (the left-out ones dropped) with their string and fret, written with the notation
    settings the fretting was calculated with. Raises ValueError without a fretting / quantized notes."""
    from music21.musicxml.m21ToXml import GeneralObjectExporter  # slow import: only when generating

    from core.sheet_music.notation import build_score
    from core.tab.musicxml import finish_tab_xml

    refresh_quantized(project_folder, track_id)
    fretting = load_fretting(project_folder, track_id, part_id)
    if fretting is None:
        raise ValueError("The track has no fretting yet")
    quantized = load_part(project_folder, track_id, part_id)
    rhythm = load_rhythm(project_folder, track_id)
    if quantized is None or rhythm is None:
        raise ValueError("The track has no quantized notes yet")
    stamp = _inputs_fingerprint(project_folder, track_id, part_id, settings)  # of the inputs as read here
    notation = class_from_dict(SheetMusicSettings, fretting.notation)  # the notes the fretting is of
    notation = replace(notation, title=settings.title, key=settings.key, tempo=settings.tempo, voices=settings.voices)
    score = build_score(
        quantized,
        notation,
        bpm=median_tempo(rhythm),
        title=_title(project_folder, track_id, settings),
        free_regions=_free_regions(project_folder, track_id),
        fretting=fretting,
    )
    xml = finish_tab_xml(GeneralObjectExporter(score).parse(), fretting.setup)

    file = tab_file(project_folder, track_id, part_id)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(xml)
    os.replace(tmp, file)
    settings_file = _settings_file(project_folder, track_id, part_id)
    tmp = settings_file.with_suffix(".tmp")
    saved = {"settings": dict_from_class(settings), "fingerprint": stamp}
    tmp.write_bytes(orjson.dumps(saved, option=orjson.OPT_INDENT_2))
    os.replace(tmp, settings_file)
    return file
