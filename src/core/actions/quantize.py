import os
from pathlib import Path

import orjson

from core.actions.notes import load_notes
from core.actions.region import get_regions
from core.actions.rhythm import load_rhythm
from core.actions.track import get_track_folder, load_track_metadata
from core.constants import TRACK_QUANTIZED_FILENAME
from core.models.quantized import Quantized
from core.models.region import Region
from core.models.rhythm import Rhythm
from core.quantize.grid import BeatGrid
from core.quantize.quantize import quantize
from core.quantize.settings import QUANTIZE_SETTINGS_KEY, QuantizeSettings
from core.serialize import class_from_dict, dict_from_class


def _quantized_file(project_folder: str, track_id: str) -> Path:
    return get_track_folder(project_folder, track_id) / TRACK_QUANTIZED_FILENAME


def region_quantize_settings(region: Region) -> QuantizeSettings:
    """The region's quantize settings (defaults for anything not set)."""
    return class_from_dict(QuantizeSettings, region.settings.get(QUANTIZE_SETTINGS_KEY, {}))


def update_quantized(project_folder: str, track_id: str) -> Quantized | None:
    """Quantize the track's notes (notes.json) on its rhythm (rhythm.json) and save it to quantized.json.

    Each note uses the quantize settings of its region (the one that won at its start in the notes merge).
    Returns None (and removes an old quantized.json) if the notes or the rhythm are missing.
    """
    file = _quantized_file(project_folder, track_id)
    notes = load_notes(project_folder, track_id)
    rhythm = load_rhythm(project_folder, track_id)
    if notes is None or rhythm is None:
        file.unlink(missing_ok=True)
        return None
    regions = get_regions(load_track_metadata(project_folder, track_id), project_folder)
    settings = {region.guid: region_quantize_settings(region) for region in regions}
    quantized = quantize(notes, rhythm, settings)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(orjson.dumps(dict_from_class(quantized)))  # compact (long lists)
    os.replace(tmp, file)
    return quantized


def load_quantized(project_folder: str, track_id: str) -> Quantized | None:
    """The quantized notes as last saved (quantized.json), or None if there are none yet."""
    file = _quantized_file(project_folder, track_id)
    if not file.is_file():
        return None
    return class_from_dict(Quantized, orjson.loads(file.read_bytes()))


def quantized_seconds(quantized: Quantized, rhythm: Rhythm) -> list[float]:
    """The quantized notes laid out on the rhythm's beats, flat for the piano roll and the synth:
    [start_sec, end_sec, pitch, velocity, ...]."""
    grid = BeatGrid(rhythm)
    flat: list[float] = []
    for note in quantized.notes:
        start = grid.position(note.bar, note.beat)
        flat += [round(grid.to_sec(start), 4), round(grid.to_sec(start + note.length), 4), note.pitch, note.velocity]
    return flat


def bar_fit_seconds(quantized: Quantized, rhythm: Rhythm) -> list[float]:
    """How well each bar fits, laid out on the rhythm's beats, flat for the beat lines:
    [start_sec, end_sec, error_beats, merged, free (0/1), ...]."""
    grid = BeatGrid(rhythm)
    flat: list[float] = []
    for bar in quantized.bars:
        start = grid.bar_start(bar.number)
        flat += [round(grid.to_sec(start), 4), round(grid.to_sec(start + bar.beats), 4), bar.error, bar.merged, int(bar.free)]
    return flat
