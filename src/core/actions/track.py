import shutil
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


def _tracks_folder(projectFolder: str) -> Path:
    """<projectFolder>/tracks"""
    return Path(projectFolder) / TRACKS_FOLDER_NAME


def _track_folder(projectFolder: str, trackId: str) -> Path:
    """<projectFolder>/tracks/<trackId>"""
    return _tracks_folder(projectFolder) / trackId


def get_tracks_in_project(projectFolder: str) -> list[Track]:
    """Every folder in <projectFolder>/tracks that has a track.json, oldest first."""
    tracksFolder = _tracks_folder(projectFolder)
    if not tracksFolder.is_dir():
        return []
    tracks = [
        load_track_metadata(projectFolder, sub.name)
        for sub in tracksFolder.iterdir()
        if sub.is_dir() and (sub / TRACK_METADATA_FILENAME).exists()
    ]
    tracks.sort(key=lambda t: t.created_at)
    return tracks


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


def create_track_from_file(projectFolder: str, mediaFile: str, name: str) -> Track:
    """Create a new track from any audio/video file: <projectFolder>/tracks/<trackId>/audio.wav + track.json."""
    trackId = str(uuid.uuid4())
    tracksFolder = _tracks_folder(projectFolder)
    tracksFolder.mkdir(exist_ok=True)
    trackFolder = tracksFolder / trackId
    trackFolder.mkdir()

    try:
        convert_to_wav(mediaFile, trackFolder / TRACK_AUDIO_FILENAME)
    except Exception:
        shutil.rmtree(trackFolder)  # don't leave a half-made track folder behind
        raise
    info = sf.info(trackFolder / TRACK_AUDIO_FILENAME)

    track = Track(
        guid=trackId,
        name=name,
        created_at=datetime.now(UTC).isoformat(),
        source=TrackSource(type="file", original=str(Path(mediaFile).resolve())),
        audio=TrackAudio(
            file=TRACK_AUDIO_FILENAME,
            sample_rate=info.samplerate,
            channels=info.channels,
            duration_sec=info.duration,
        ),
    )
    save_track_metadata(projectFolder, track)
    return track
