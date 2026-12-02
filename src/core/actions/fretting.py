import dataclasses
import os
from bisect import bisect_right
from fractions import Fraction
from pathlib import Path

import orjson

from core.actions.parts import part_folder, part_hash
from core.actions.quantize import load_part, refresh_quantized, region_quantize_settings
from core.actions.region import get_regions
from core.actions.rhythm import load_rhythm
from core.actions.sheet_music import load_sheet_music_settings
from core.actions.track import get_track_folder, load_track_metadata
from core.constants import TRACK_FRETTING_FILENAME, TRACK_RHYTHM_FILENAME
from core.fingerprint import fingerprint
from core.fretting.fretting import NoteIn, fret_notes
from core.fretting.settings import FRETTING_SETTINGS_KEY, FrettingPreferences, FrettingSetup
from core.models.fretting import LEFT_OUT_RANGE, FretBar, FrettedNote, Fretting, HandPosition, LeftOutNote
from core.models.region import Region
from core.models.rhythm import Rhythm
from core.quantize.grid import BeatGrid
from core.serialize import class_from_dict, dict_from_class
from core.sheet_music.notation import VOICE_BASS, ScoreNote, bar_starts, score_notes


# the sheet music settings that change the notes the fretting works on (score_notes: voices, timing)
NOTE_SETTINGS = ("voices", "bass_split", "staff", "beat_unit", "free_time_rounding")


def fretting_file(project_folder: str, track_id: str, part_id: str) -> Path:
    return part_folder(project_folder, track_id, part_id) / TRACK_FRETTING_FILENAME


def region_fretting_preferences(region: Region) -> FrettingPreferences:
    """The region's fretting preferences (defaults for anything not set)."""
    return class_from_dict(FrettingPreferences, region.settings.get(FRETTING_SETTINGS_KEY, {}))


def load_fretting(project_folder: str, track_id: str, part_id: str) -> Fretting | None:
    """The part's fretting as last calculated (fretting.json), or None if it never was."""
    file = fretting_file(project_folder, track_id, part_id)
    if not file.is_file():
        return None
    return class_from_dict(Fretting, orjson.loads(file.read_bytes()))


def load_fretting_setup(project_folder: str, track_id: str, part_id: str) -> FrettingSetup:
    """The setup the part's fretting was last calculated with (defaults if it never was)."""
    fretting = load_fretting(project_folder, track_id, part_id)
    return fretting.setup if fretting else FrettingSetup()


def _inputs_fingerprint(project_folder: str, track_id: str, part_id: str, setup: FrettingSetup) -> str:
    """What the fretting is made from: the part's quantized notes, the rhythm, the setup, the notation settings
    whose notes it uses, which regions are in free time and every region's fretting preferences."""
    folder = get_track_folder(project_folder, track_id)
    regions = get_regions(load_track_metadata(project_folder, track_id), project_folder)
    return fingerprint(
        [folder / TRACK_RHYTHM_FILENAME],
        {
            "part": part_hash(project_folder, track_id, part_id),
            "setup": dict_from_class(setup),
            "notation": {  # only the settings that change which notes it frets (not title, key, tempo)
                name: value
                for name, value in dict_from_class(load_sheet_music_settings(project_folder, track_id, part_id)).items()
                if name in NOTE_SETTINGS
            },
            "free_regions": sorted(r.guid for r in regions if region_quantize_settings(r).free_time),
            "preferences": {r.guid: dict_from_class(region_fretting_preferences(r)) for r in regions},
        },
    )


def fretting_out_of_date(project_folder: str, track_id: str, part_id: str) -> bool:
    """The part's fretting's inputs changed since it was calculated (also True without a fingerprint). False
    when there is no fretting."""
    file = fretting_file(project_folder, track_id, part_id)
    if not file.is_file():
        return False
    saved = orjson.loads(file.read_bytes())
    stored = saved.get("fingerprint")
    if not stored:
        return True
    setup = class_from_dict(FrettingSetup, saved.get("setup", {}))
    return stored != _inputs_fingerprint(project_folder, track_id, part_id, setup)


def _fit(notes: list[ScoreNote], setup: FrettingSetup) -> tuple[list[ScoreNote], int, int]:
    """Transpose every note, then (fit_range) move the ones outside the playable range by octaves into it.
    Notes that land on a note of the same pitch starting at the same time (an octave double) are dropped
    (the longer one kept). Returns (the notes, as changed copies; how many were moved; how many dropped)."""
    low, high = setup.fit_pitches() if setup.fit_range else (0, 127)
    moved = 0
    result: dict[tuple[Fraction, int], ScoreNote] = {}
    dropped = 0
    for n in notes:
        pitch = n.pitch + setup.transpose
        if setup.fit_range:
            fitted = pitch
            while fitted < low:
                fitted += 12
            while fitted > high:
                fitted -= 12
            moved += fitted != pitch
            pitch = fitted
        pitch = min(max(pitch, 0), 127)
        key = (n.start, pitch)
        other = result.get(key)
        if other is not None:
            dropped += 1
            if n.length <= other.length:
                continue
        result[key] = dataclasses.replace(n, pitch=pitch)
    return sorted(result.values(), key=lambda n: (n.start, n.pitch)), moved, dropped


def calculate_fretting(project_folder: str, track_id: str, setup: FrettingSetup, part_id: str) -> Fretting:
    """String + fret for every note of one part's score (the notes its sheet music writes, with the settings
    it was last generated with), saved to its fretting.json. Raises ValueError without quantized notes / on a bad setup."""
    refresh_quantized(project_folder, track_id)
    quantized = load_part(project_folder, track_id, part_id)
    rhythm = load_rhythm(project_folder, track_id)
    if quantized is None or rhythm is None or not quantized.bars:
        raise ValueError("The track has no quantized notes yet")
    open_pitches = setup.open_pitches()
    if not 0 <= setup.capo < setup.max_fret:
        raise ValueError("The capo must be below the max fret")
    if setup.fit_range and not setup.capo < setup.fit_fret <= setup.max_fret:
        raise ValueError("The fit-to-range fret must be above the capo and at most the max fret")
    stamp = _inputs_fingerprint(project_folder, track_id, part_id, setup)  # of the inputs as read here
    track = load_track_metadata(project_folder, track_id)
    regions = get_regions(track, project_folder)
    notation = load_sheet_music_settings(project_folder, track_id, part_id)
    free_regions = {r.guid for r in regions if region_quantize_settings(r).free_time}
    preferences = {r.guid: region_fretting_preferences(r) for r in regions}

    notes, moved, merged = _fit(score_notes(quantized, notation, free_regions), setup)
    starts = bar_starts(quantized)
    numbers = [bar.number for bar in quantized.bars]
    offsets = [starts[number] for number in numbers]
    grid = BeatGrid(rhythm)
    origin = grid.bar_start(numbers[0])  # beat position of the first quantized bar

    def to_sec(beats: Fraction) -> float:
        return grid.to_sec(origin + beats)

    def bar_beat(beats: Fraction) -> tuple[int, Fraction]:
        b = max(bisect_right(offsets, beats) - 1, 0)
        return numbers[b], beats - offsets[b]

    rings = []
    inputs = []
    for n in notes:
        q = n.source
        ring_end = max(n.start + n.length, starts[q.bar] + q.beat + q.length)
        rings.append(ring_end - n.start)
        inputs.append(NoteIn(n.start, to_sec(n.start), to_sec(ring_end), n.pitch, n.voice, q.region))
    result = fret_notes(inputs, open_pitches, setup.capo, setup.max_fret, preferences)

    bars = {number: FretBar(number) for number in numbers}
    fretted: list[FrettedNote] = []
    left_out: list[LeftOutNote] = []
    for n, ring, out in zip(notes, rings, result.notes):
        bar, beat = bar_beat(n.start)
        fields = dict(
            bar=bar,
            beat=beat,
            length=n.length,
            ring=ring,
            pitch=n.pitch,
            velocity=n.velocity,
            region=n.source.region,
            voice=n.voice,
        )
        if out.string == 0:
            left_out.append(LeftOutNote(**fields, reason=out.reason))
            bars[bar].left_out += 1
        else:
            fretted.append(
                FrettedNote(
                    **fields,
                    string=out.string,
                    fret=out.fret,
                    stroke=n.source.stroke,
                    stroke_sure=n.source.stroke_sure,
                )
            )
    hand: list[HandPosition] = []
    for step in result.steps:
        bar, beat = bar_beat(notes[step.first_note].start)
        hand.append(
            HandPosition(
                bar, beat, step.position, step.reach, step.fretted, step.barre, step.partials, step.held
            )
        )
        bars[bar].stretches += step.big_stretch
        bars[bar].jumps += step.hard_jump
    fretted.sort(key=lambda f: (f.bar, f.beat, f.string))

    used_regions = {n.source.region for n in notes}
    fretting = Fretting(
        setup=setup,
        notation=dict_from_class(notation),
        preferences={guid: dict_from_class(p) for guid, p in preferences.items() if guid in used_regions},
        fingerprint=stamp,
        moved=moved,
        merged=merged,
        notes=fretted,
        left_out=left_out,
        hand=hand,
        bars=[bars[number] for number in numbers],
    )
    file = fretting_file(project_folder, track_id, part_id)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(orjson.dumps(dict_from_class(fretting)))  # compact (long lists)
    os.replace(tmp, file)
    return fretting


def fretting_view(fretting: Fretting, rhythm: Rhythm) -> dict[str, list]:
    """The fretting laid out on the rhythm's beats, flat for the tab roll, the synth and the problem tint.

    A note sounds until its string is played again or its real end (whichever is first), like on a guitar:
    - notes: [start_sec, end_sec, string, fret, pitch, bass (0/1), ...] (end = where it stops sounding)
    - synth: [start_sec, end_sec, pitch, velocity, ...]
    - left_out: [start_sec, end_sec, pitch, out of range (0/1), ...]
    - hand: [start_sec, position, reach, fretted (0/1), ...] per step
    - shapes: [[barre, partials, held], ...] per step (as in HandPosition), for the fretboard
    - problems: [start_sec, end_sec, left_out, stretches, jumps, ...] for the bars that have any
    - strokes: [start_sec, 1 down / -1 up, from the audio (0/1), ...] per strum
    """
    grid = BeatGrid(rhythm)
    starts = [grid.position(n.bar, n.beat) for n in fretting.notes]
    next_on_string: dict[int, Fraction] = {}
    ends: list[Fraction] = [Fraction(0)] * len(starts)
    for i in sorted(range(len(starts)), key=lambda i: starts[i], reverse=True):  # last first
        note = fretting.notes[i]
        end = starts[i] + note.ring
        following = next_on_string.get(note.string)
        ends[i] = min(end, following) if following is not None else end
        next_on_string[note.string] = starts[i]
    notes: list[float] = []
    synth: list[float] = []
    strokes: list[float] = []
    stroked: set[Fraction] = set()
    for note, start, end in zip(fretting.notes, starts, ends):
        a, b = round(grid.to_sec(start), 4), round(grid.to_sec(end), 4)
        notes += [a, b, note.string, note.fret, note.pitch, int(note.voice == VOICE_BASS)]
        synth += [a, b, note.pitch, note.velocity]
        if note.stroke and start not in stroked:
            stroked.add(start)
            strokes += [a, 1 if note.stroke == "down" else -1, int(note.stroke_sure)]
    left_out: list[float] = []
    for note in fretting.left_out:
        start = grid.position(note.bar, note.beat)
        left_out += [
            round(grid.to_sec(start), 4),
            round(grid.to_sec(start + note.ring), 4),
            note.pitch,
            int(note.reason == LEFT_OUT_RANGE),
        ]
    hand: list[float] = []
    shapes: list[list] = []
    for h in fretting.hand:
        hand += [round(grid.to_sec(grid.position(h.bar, h.beat)), 4), h.position, h.reach, int(h.fretted)]
        shapes.append([h.barre, h.partials, h.held])
    problems: list[float] = []
    for bar in fretting.bars:
        if bar.left_out or bar.stretches or bar.jumps:
            start = grid.bar_start(bar.number)
            problems += [
                round(grid.to_sec(start), 4),
                round(grid.to_sec(start + grid.bar_beats(bar.number)), 4),
                bar.left_out,
                bar.stretches,
                bar.jumps,
            ]
    return {
        "notes": notes,
        "synth": synth,
        "left_out": left_out,
        "hand": hand,
        "shapes": shapes,
        "problems": problems,
        "strokes": strokes,
    }
