import os
from pathlib import Path

import orjson

from core.actions.notes import get_notes_folder, load_notes, update_notes
from core.actions.region import get_regions
from core.actions.rhythm import load_rhythm
from core.actions.track import get_track_audio_file, get_track_folder, load_track_metadata
from core.constants import (
    NOTES_MERGED_FILENAME,
    TRACK_QUANTIZE_HARMONICS_FILENAME,
    TRACK_QUANTIZE_HIDDEN_FILENAME,
    TRACK_QUANTIZE_PARTS_FILENAME,
    TRACK_QUANTIZE_STROKES_FILENAME,
    TRACK_QUANTIZED_FILENAME,
    TRACK_RHYTHM_FILENAME,
)
from core.fingerprint import fingerprint
from core.models.quantized import ALL_PART, PartNotes, Quantized, part_view
from core.models.region import Region
from core.models.rhythm import Rhythm
from core.quantize.grid import BeatGrid
from core.quantize.marks import HARMONICS, HIDDEN, FoundNotes, NoteMarks
from core.quantize.parts import NO_SPLIT, SPLITTERS, PartsSetup, part_color
from core.quantize.quantize import quantize
from core.quantize.settings import QUANTIZE_SETTINGS_KEY, QuantizeSettings
from core.quantize.strokes import (
    STROKE_CHOICES,
    STROKES_AUDIO,
    STROKES_OFF,
    apply_strokes,
    measure_slope,
    part_strums,
    strum_key,
    strum_pitches,
)
from core.serialize import class_from_dict, dict_from_class


def _quantized_file(project_folder: str, track_id: str) -> Path:
    return get_track_folder(project_folder, track_id) / TRACK_QUANTIZED_FILENAME


def _parts_file(project_folder: str, track_id: str) -> Path:
    return get_track_folder(project_folder, track_id) / TRACK_QUANTIZE_PARTS_FILENAME


def load_parts_setup(project_folder: str, track_id: str) -> PartsSetup:
    """How the track's quantized notes are split into parts (no split if never set)."""
    file = _parts_file(project_folder, track_id)
    setup = class_from_dict(PartsSetup, orjson.loads(file.read_bytes())) if file.is_file() else PartsSetup()
    if setup.splitter not in SPLITTERS:
        setup.splitter, setup.settings = NO_SPLIT, {}
    if setup.strokes not in STROKE_CHOICES:
        setup.strokes = STROKES_OFF
    return setup


def save_parts_setup(project_folder: str, track_id: str, setup: PartsSetup) -> None:
    _parts_file(project_folder, track_id).write_bytes(orjson.dumps(dict_from_class(setup), option=orjson.OPT_INDENT_2))


_MARKS_FILENAMES = {HARMONICS: TRACK_QUANTIZE_HARMONICS_FILENAME, HIDDEN: TRACK_QUANTIZE_HIDDEN_FILENAME}


def _marks_file(project_folder: str, track_id: str, kind: str) -> Path:
    return get_track_folder(project_folder, track_id) / _MARKS_FILENAMES[kind]


def load_marks(project_folder: str, track_id: str, kind: str) -> NoteMarks:
    """The notes marked (HARMONICS / HIDDEN) and whether those marks are on (none, on: if never saved)."""
    file = _marks_file(project_folder, track_id, kind)
    return class_from_dict(NoteMarks, orjson.loads(file.read_bytes())) if file.is_file() else NoteMarks()


def load_harmonic_marks(project_folder: str, track_id: str) -> NoteMarks:
    return load_marks(project_folder, track_id, HARMONICS)


def _save_marks(project_folder: str, track_id: str, kind: str, marks: NoteMarks) -> None:
    _marks_file(project_folder, track_id, kind).write_bytes(orjson.dumps(dict_from_class(marks)))


def paint_marks(project_folder: str, track_id: str, kind: str, notes: list[tuple[float, int]], on: bool) -> None:
    """Mark (on) or unmark these notes (time: a quantized note's start, pitch) as HARMONICS / HIDDEN."""
    marks = load_marks(project_folder, track_id, kind)
    found = FoundNotes(load_notes(project_folder, track_id) or [])
    targets = {found.key(seconds, pitch) for seconds, pitch in notes}
    marks.notes = [m for m in marks.notes if found.claim(m) not in targets] + (sorted(targets) if on else [])
    _save_marks(project_folder, track_id, kind, marks)


def set_marks_enabled(project_folder: str, track_id: str, kind: str, enabled: bool) -> None:
    marks = load_marks(project_folder, track_id, kind)
    marks.enabled = enabled
    _save_marks(project_folder, track_id, kind, marks)


def region_quantize_settings(region: Region) -> QuantizeSettings:
    """The region's quantize settings (defaults for anything not set)."""
    return class_from_dict(QuantizeSettings, region.settings.get(QUANTIZE_SETTINGS_KEY, {}))


def update_quantized(project_folder: str, track_id: str) -> Quantized | None:
    """Quantize the track's notes (notes.json) on its rhythm (rhythm.json) and save it to quantized.json.

    Each note uses the quantize settings of its region (the one that won at its start in the notes merge).
    Then the notes are split into parts (quantize_parts.json), switched-off parts marked as not enabled, and
    (if switched on) the strums get their stroke directions; the notes marked as harmonics / hidden get their flags.
    Returns None (and removes an old quantized.json) if the notes or the rhythm are missing.
    """
    file = _quantized_file(project_folder, track_id)
    notes = load_notes(project_folder, track_id)
    rhythm = load_rhythm(project_folder, track_id)
    if notes is None or rhythm is None:
        file.unlink(missing_ok=True)
        return None
    stamp = _inputs_fingerprint(project_folder, track_id)  # of the inputs as read here
    regions = get_regions(load_track_metadata(project_folder, track_id), project_folder)
    settings = {region.guid: region_quantize_settings(region) for region in regions}
    placed = quantize(notes, rhythm, settings)
    setup = load_parts_setup(project_folder, track_id)
    splitter = SPLITTERS[setup.splitter]
    parts = splitter.split(placed, rhythm, class_from_dict(splitter.settings, setup.settings))
    for part in parts:
        part.enabled = part.id not in setup.off
    quantized = Quantized(placed.bars, parts, stamp)
    if setup.strokes != STROKES_OFF:
        grid = BeatGrid(rhythm)
        slopes = _strum_slopes(project_folder, track_id, quantized, grid) if setup.strokes == STROKES_AUDIO else {}
        apply_strokes(quantized, setup.strokes, grid, slopes)
    harmonics = load_marks(project_folder, track_id, HARMONICS).notes
    hidden = load_marks(project_folder, track_id, HIDDEN).notes
    if harmonics or hidden:
        grid = BeatGrid(rhythm)
        found = FoundNotes(notes)
        harmonics_found, hidden_found = found.claimed(harmonics), found.claimed(hidden)
        for part in quantized.parts:
            for note in part.notes:
                key = found.key(grid.to_sec(grid.position(note.bar, note.beat)), note.pitch)
                note.harmonic = key in harmonics_found
                note.hidden = key in hidden_found
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(orjson.dumps(dict_from_class(quantized)))  # compact (long lists)
    os.replace(tmp, file)
    return quantized


def audio_stamp(project_folder: str, track_id: str) -> str:
    stat = get_track_audio_file(project_folder, load_track_metadata(project_folder, track_id)).stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def _inputs_fingerprint(project_folder: str, track_id: str) -> str:
    """What the quantized notes are made from: the notes, the rhythm, every region's quantize settings, the
    split into parts (and stroke directions), the notes marked as harmonics / hidden and, for stroke directions from the
    audio, the audio."""
    folder = get_track_folder(project_folder, track_id)
    regions = get_regions(load_track_metadata(project_folder, track_id), project_folder)
    setup = load_parts_setup(project_folder, track_id)
    return fingerprint(
        [get_notes_folder(project_folder, track_id) / NOTES_MERGED_FILENAME, folder / TRACK_RHYTHM_FILENAME],
        {
            "regions": {r.guid: dict_from_class(region_quantize_settings(r)) for r in regions},
            "parts": dict_from_class(setup),
            "audio": audio_stamp(project_folder, track_id) if setup.strokes == STROKES_AUDIO else "",
            "harmonics": sorted(load_marks(project_folder, track_id, HARMONICS).notes),
            "hidden": sorted(load_marks(project_folder, track_id, HIDDEN).notes),
        },
    )


def refresh_quantized(project_folder: str, track_id: str) -> None:
    """Bring the notes and the quantized notes up to date: the notes (regions changed since), then quantize
    again only if anything it is made from changed since quantized.json was saved. Every later step (sheet
    music, fretting, tab) runs this first, so they never work on (or compare against) old quantized notes."""
    update_notes(project_folder, track_id)
    file = _quantized_file(project_folder, track_id)
    stored = orjson.loads(file.read_bytes()).get("fingerprint") if file.is_file() else None
    if stored != _inputs_fingerprint(project_folder, track_id):
        update_quantized(project_folder, track_id)


def _strum_slopes(project_folder: str, track_id: str, quantized: Quantized, grid: BeatGrid) -> dict[str, float | None]:
    """Every strum measured in the track's audio (measure_slope). Kept in quantize_strokes.json, so only strums
    not measured before are (the audio is only read for those); thrown away when the audio changes."""
    import soundfile as sf

    file = get_track_folder(project_folder, track_id) / TRACK_QUANTIZE_STROKES_FILENAME
    audio_file = get_track_audio_file(project_folder, load_track_metadata(project_folder, track_id))
    stamp = audio_stamp(project_folder, track_id)
    cache = orjson.loads(file.read_bytes()) if file.is_file() else {}
    slopes: dict[str, float | None] = cache.get("slopes", {}) if cache.get("audio") == stamp else {}
    wanted = {}
    for strums in part_strums(quantized):
        for (bar, beat), notes in strums.items():
            seconds = grid.to_sec(grid.position(bar, beat))
            pitches = strum_pitches(notes)
            wanted[strum_key(seconds, pitches)] = (seconds, pitches)
    missing = [key for key in wanted if key not in slopes]
    if missing:
        samples, sample_rate = sf.read(audio_file, dtype="float32", always_2d=True)
        audio = samples.mean(axis=1)
        filters: dict = {}
        for key in missing:
            slopes[key] = measure_slope(audio, sample_rate, *wanted[key], filters)
        file.write_bytes(orjson.dumps({"audio": stamp, "slopes": slopes}))
    return {key: slopes[key] for key in wanted}


def load_quantized(project_folder: str, track_id: str) -> Quantized | None:
    """The quantized notes as last saved (quantized.json), or None if there are none yet."""
    file = _quantized_file(project_folder, track_id)
    if not file.is_file():
        return None
    data = orjson.loads(file.read_bytes())
    if "parts" not in data:  # saved before there were parts: all its notes are one part
        data["parts"] = [{"id": ALL_PART, "name": "All notes", "notes": data.get("notes", [])}]
    return class_from_dict(Quantized, data)


def load_part(project_folder: str, track_id: str, part_id: str = ALL_PART) -> PartNotes | None:
    """The bars + one part's notes as last saved, or None if there are no quantized notes / no such part.
    Without the hidden notes, when hiding is on (what the later steps work on)."""
    quantized = load_quantized(project_folder, track_id)
    part = None if quantized is None else part_view(quantized, part_id)
    if part is not None and load_marks(project_folder, track_id, HIDDEN).enabled:
        part = PartNotes(part.bars, [n for n in part.notes if not n.hidden])
    return part


def quantized_seconds(
    quantized: Quantized, rhythm: Rhythm
) -> tuple[list[float], list[int], list[float], list[int], list[int]]:
    """The notes of the enabled parts laid out on the rhythm's beats, flat for the piano roll and the synth:
    [start_sec, end_sec, pitch, velocity, ...]; for each note the index of its part (in quantized.parts); the
    strums' stroke directions: [start_sec, 1 down / -1 up, from the audio (0/1), ...]; for each note whether it
    is marked as a harmonic (0/1); for each note whether it is hidden (0/1)."""
    grid = BeatGrid(rhythm)
    flat: list[float] = []
    note_parts: list[int] = []
    strokes: list[float] = []
    harmonics: list[int] = []
    hidden: list[int] = []
    for index, part in enumerate(quantized.parts):
        if not part.enabled:
            continue
        stroked: set[tuple] = set()
        for note in part.notes:
            start = grid.position(note.bar, note.beat)
            sec = round(grid.to_sec(start), 4)
            flat += [sec, round(grid.to_sec(start + note.length), 4), note.pitch, note.velocity]
            note_parts.append(index)
            harmonics.append(int(note.harmonic))
            hidden.append(int(note.hidden))
            if note.stroke and (note.bar, note.beat) not in stroked:
                stroked.add((note.bar, note.beat))
                strokes += [sec, 1 if note.stroke == "down" else -1, int(note.stroke_sure)]
    return flat, note_parts, strokes, harmonics, hidden


def parts_summary(quantized: Quantized) -> list[dict]:
    """The parts as shown in the Quantized tab: [{id, name, color, count, enabled}, ...]."""
    return [
        {"id": p.id, "name": p.name, "color": part_color(i), "count": len(p.notes), "enabled": p.enabled}
        for i, p in enumerate(quantized.parts)
    ]


def bar_fit_seconds(quantized: Quantized, rhythm: Rhythm) -> list[float]:
    """How well each bar fits, laid out on the rhythm's beats, flat for the beat lines:
    [start_sec, end_sec, error_beats, merged, free (0/1), ...]."""
    grid = BeatGrid(rhythm)
    flat: list[float] = []
    for bar in quantized.bars:
        start = grid.bar_start(bar.number)
        flat += [round(grid.to_sec(start), 4), round(grid.to_sec(start + bar.beats), 4), bar.error, bar.merged, int(bar.free)]
    return flat
