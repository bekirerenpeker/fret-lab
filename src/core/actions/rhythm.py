import os
from pathlib import Path

import orjson
import soundfile as sf

from core.actions.track import (
    get_track_audio_file,
    get_track_folder,
    get_tracks_in_project,
    load_track_metadata,
)
from core.constants import TRACK_RHYTHM_FILENAME
from core.models.rhythm import Rhythm
from core.models.track import Track
from core.rhythm.beats import CancelFn, ProgressFn, compute_beats
from core.rhythm.settings import RhythmSettings
from core.serialize import class_from_dict, dict_from_class

SAME_TIMING_SEC = 0.01  # tracks whose durations differ by less than this share their timing


def _rhythm_file(project_folder: str, track_id: str) -> Path:
    return get_track_folder(project_folder, track_id) / TRACK_RHYTHM_FILENAME


def load_rhythm(project_folder: str, track_id: str) -> Rhythm | None:
    """The track's rhythm (rhythm.json), or None if it wasn't calculated yet."""
    file = _rhythm_file(project_folder, track_id)
    if not file.is_file():
        return None
    return class_from_dict(Rhythm, orjson.loads(file.read_bytes()))


def _save_rhythm(project_folder: str, track_id: str, rhythm: Rhythm) -> None:
    file = _rhythm_file(project_folder, track_id)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(orjson.dumps(dict_from_class(rhythm)))  # compact, like notes.json (long lists)
    os.replace(tmp, file)


def calculate_rhythm(
    project_folder: str,
    track_id: str,
    settings: dict,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> Rhythm:
    """Find the track's beats and bars and save them (replacing an old rhythm).

    settings: RhythmSettings values (missing ones = defaults). Nothing is written if this fails or is
    cancelled (raises BeatsCancelled).
    """
    resolved = class_from_dict(RhythmSettings, settings)
    track = load_track_metadata(project_folder, track_id)
    samples, sample_rate = sf.read(get_track_audio_file(project_folder, track), dtype="float32", always_2d=True)
    beats = compute_beats(samples, sample_rate, resolved, on_progress=on_progress, should_cancel=should_cancel)
    rhythm = Rhythm(
        beats=beats.beats,
        downbeats=beats.downbeats,
        settings=dict_from_class(resolved),
        calculated_on=track_id,
    )
    _save_rhythm(project_folder, track_id, rhythm)
    return rhythm


def tracks_with_same_timing(project_folder: str, track_id: str) -> list[Track]:
    """The other tracks a rhythm can be copied from: the ones as long as this one (e.g. its stems)."""
    duration = load_track_metadata(project_folder, track_id).audio.duration_sec
    return [
        track
        for track in get_tracks_in_project(project_folder)
        if track.guid != track_id and abs(track.audio.duration_sec - duration) < SAME_TIMING_SEC
    ]


def copy_rhythm(
    project_folder: str,
    from_track_id: str,
    to_track_id: str,
    settings: dict,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> Rhythm:
    """Give to_track the rhythm of from_track (replacing its old one).

    If from_track has no rhythm yet, it is calculated there first with these settings (and saved there too).
    """
    if from_track_id not in {t.guid for t in tracks_with_same_timing(project_folder, to_track_id)}:
        raise ValueError("The tracks don't have the same length, so their beats wouldn't line up")
    rhythm = load_rhythm(project_folder, from_track_id)
    if rhythm is None:
        rhythm = calculate_rhythm(
            project_folder, from_track_id, settings, on_progress=on_progress, should_cancel=should_cancel
        )
    _save_rhythm(project_folder, to_track_id, rhythm)
    return rhythm
