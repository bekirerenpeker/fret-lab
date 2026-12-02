import shutil
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

import orjson
import soundfile as sf

from core.audio import convert_to_wav
from core.constants import (
    TRACK_AUDIO_FILENAME,
    TRACK_METADATA_FILENAME,
    TRACKS_FOLDER_NAME,
)
from core.models.track import Track, TrackAudio, TrackSource
from core.serialize import class_from_dict
from core.youtube import CancelFn as YoutubeCancelFn
from core.youtube import ProgressFn as YoutubeProgressFn
from core.youtube import VideoInfo, YoutubeCancelled, download_audio


def _tracks_folder(projectFolder: str) -> Path:
    """<projectFolder>/tracks"""
    return Path(projectFolder) / TRACKS_FOLDER_NAME


def _track_folder(projectFolder: str, trackId: str) -> Path:
    """<projectFolder>/tracks/<trackId>"""
    return _tracks_folder(projectFolder) / trackId


def get_tracks_in_project(projectFolder: str) -> list[Track]:
    """Every folder in <projectFolder>/tracks that has a track.json, in the list's order (Track.order; tracks
    without one after those, oldest first)."""
    tracksFolder = _tracks_folder(projectFolder)
    if not tracksFolder.is_dir():
        return []
    tracks = [
        load_track_metadata(projectFolder, sub.name)
        for sub in tracksFolder.iterdir()
        if sub.is_dir() and (sub / TRACK_METADATA_FILENAME).exists()
    ]
    tracks.sort(key=lambda t: (t.order is None, t.order or 0, t.created_at))
    return tracks


def set_track_order(projectFolder: str, trackIds: list[str]) -> None:
    """Number the tracks 0, 1, ... in this order (ids not given keep their place after them); only the
    track.json files whose number changes are written."""
    tracks = {t.guid: t for t in get_tracks_in_project(projectFolder)}
    ordered = [tracks[i] for i in trackIds if i in tracks]
    ordered += [t for t in tracks.values() if t.guid not in trackIds]
    for index, track in enumerate(ordered):
        if track.order != index:
            track.order = index
            save_track_metadata(projectFolder, track)


def next_track_order(projectFolder: str) -> int:
    """The order for a new track: at the end of the list (older tracks get their numbers first)."""
    tracks = get_tracks_in_project(projectFolder)
    set_track_order(projectFolder, [t.guid for t in tracks])
    return len(tracks)


def track_exists(projectFolder: str, trackId: str) -> bool:
    """True if <projectFolder>/tracks/<trackId> is a real track folder (has a track.json)."""
    if not trackId:
        return False
    trackFolder = _track_folder(projectFolder, trackId)
    # the id must name a folder directly inside tracks/ (no "..", no nested paths)
    if trackFolder.resolve().parent != _tracks_folder(projectFolder).resolve():
        return False
    return (trackFolder / TRACK_METADATA_FILENAME).is_file()


def get_track_folder(projectFolder: str, trackId: str) -> Path:
    """<projectFolder>/tracks/<trackId>"""
    return _track_folder(projectFolder, trackId)


def get_track_audio_file(projectFolder: str, track: Track) -> Path:
    """Path of the track's WAV: <projectFolder>/tracks/<track.guid>/<track.audio.file>."""
    return _track_folder(projectFolder, track.guid) / track.audio.file


def load_track_metadata(projectFolder: str, trackId: str) -> Track:
    """Read <projectFolder>/tracks/<trackId>/track.json into a Track."""
    metadataFile = _track_folder(projectFolder, trackId) / TRACK_METADATA_FILENAME
    return class_from_dict(Track, orjson.loads(metadataFile.read_bytes()))


def save_track_metadata(projectFolder: str, track: Track) -> None:
    """Write a Track to <projectFolder>/tracks/<track.guid>/track.json (created if missing, overwritten if not)."""
    metadataFile = _track_folder(projectFolder, track.guid) / TRACK_METADATA_FILENAME
    metadataFile.write_bytes(orjson.dumps(track, option=orjson.OPT_INDENT_2))


def delete_track(projectFolder: str, trackId: str) -> None:
    """Delete the whole <projectFolder>/tracks/<trackId> folder."""
    trackFolder = _track_folder(projectFolder, trackId)
    # Safety: only delete a real track folder directly inside tracks/
    # (an empty or odd trackId must never delete tracks/ itself or anything else).
    if (
        not trackId
        or trackFolder.resolve().parent != _tracks_folder(projectFolder).resolve()
        or not (trackFolder / TRACK_METADATA_FILENAME).exists()
    ):
        raise ValueError(f"Not a track folder: {trackFolder}")
    shutil.rmtree(trackFolder)
    set_track_order(projectFolder, [t.guid for t in get_tracks_in_project(projectFolder)])  # close the gap


def create_track_from_file(projectFolder: str, mediaFile: str, name: str) -> Track:
    """Create a new track from any audio/video file: <projectFolder>/tracks/<trackId>/audio.wav + track.json."""
    return _create_track(projectFolder, mediaFile, name, TrackSource(type="file", original=str(Path(mediaFile).resolve())))


def create_track_from_youtube(
    projectFolder: str,
    url: str,
    start_sec: float | None,
    end_sec: float | None,
    name: str | None,
    *,
    on_progress: YoutubeProgressFn | None = None,
    should_cancel: YoutubeCancelFn | None = None,
) -> Track:
    """Create a new track from a YouTube video's audio, optionally only start_sec..end_sec of it.

    name None / empty = the video's title. Raises ValueError (bad link, times outside the video, ...)
    or YoutubeCancelled; nothing is left behind then.
    """

    def check(info: VideoInfo) -> None:
        if info.duration_sec is None:
            return
        length = _format_time(info.duration_sec)
        if start_sec is not None and start_sec >= info.duration_sec:
            raise ValueError(f"The start is after the end of the video ({length}).")
        if end_sec is not None and end_sec > info.duration_sec + 0.5:
            raise ValueError(f"The end is after the end of the video ({length}).")

    with tempfile.TemporaryDirectory(prefix="fretlab_youtube_") as folder:
        audio = download_audio(url, Path(folder), on_progress=on_progress, should_cancel=should_cancel, check=check)
        if should_cancel and should_cancel():
            raise YoutubeCancelled()
        source = TrackSource(
            type="youtube",
            original={"url": url, "title": audio.info.title, "start_sec": start_sec, "end_sec": end_sec},
        )
        return _create_track(projectFolder, audio.file, (name or "").strip() or audio.info.title, source, start_sec, end_sec)


def _format_time(seconds: float) -> str:
    minutes, sec = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{sec:02d}" if hours else f"{minutes}:{sec:02d}"


def _create_track(
    projectFolder: str,
    mediaFile: str | Path,
    name: str,
    source: TrackSource,
    start_sec: float | None = None,
    end_sec: float | None = None,
) -> Track:
    """A new track folder with the media converted to audio.wav (optionally only start..end) + track.json."""
    trackId = str(uuid.uuid4())
    tracksFolder = _tracks_folder(projectFolder)
    tracksFolder.mkdir(exist_ok=True)
    trackFolder = tracksFolder / trackId
    trackFolder.mkdir()

    try:
        convert_to_wav(mediaFile, trackFolder / TRACK_AUDIO_FILENAME, start_sec, end_sec)
        if sf.info(trackFolder / TRACK_AUDIO_FILENAME).frames == 0:
            raise ValueError("The chosen part has no audio.")
    except Exception:
        shutil.rmtree(trackFolder)  # don't leave a half-made track folder behind
        raise
    info = sf.info(trackFolder / TRACK_AUDIO_FILENAME)

    track = Track(
        guid=trackId,
        name=name,
        created_at=datetime.now(UTC).isoformat(),
        source=source,
        audio=TrackAudio(
            file=TRACK_AUDIO_FILENAME,
            sample_rate=info.samplerate,
            channels=info.channels,
            duration_sec=info.duration,
        ),
        order=next_track_order(projectFolder),
    )
    save_track_metadata(projectFolder, track)
    return track
