"""Downloading a video's audio with yt-dlp (audio stream only, no video)."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yt_dlp
from yt_dlp.utils import DownloadCancelled, DownloadError

ProgressFn = Callable[[float], None]  # 0..1
CancelFn = Callable[[], bool]

UPDATE_HINT = (
    "If the video plays fine in the browser, yt-dlp may need an update (YouTube changes often): "
    "run `pip install -U yt-dlp` in the app's environment."
)


class YoutubeCancelled(Exception):
    pass


class _SilentLogger:
    """yt-dlp prints errors even when quiet; they are raised and shown in the app instead."""

    def debug(self, msg: str) -> None:
        pass

    info = warning = error = debug


@dataclass
class VideoInfo:
    title: str
    duration_sec: float | None  # None for live streams / unknown


@dataclass
class DownloadedAudio:
    file: Path
    info: VideoInfo


def _options(folder: Path, on_progress: ProgressFn | None, should_cancel: CancelFn | None) -> dict:
    def hook(status: dict) -> None:
        if should_cancel and should_cancel():
            raise DownloadCancelled()
        if on_progress and status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate")
            if total:
                on_progress(min(1.0, status.get("downloaded_bytes", 0) / total))

    return {
        "format": "bestaudio/best",  # the audio stream alone if there is one
        "outtmpl": str(folder / "audio.%(ext)s"),
        "noplaylist": True,  # a video URL that is also in a playlist: only the video
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _SilentLogger(),
        "progress_hooks": [hook],
    }


def download_audio(
    url: str,
    folder: Path,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
    check: Callable[[VideoInfo], None] | None = None,
) -> DownloadedAudio:
    """Download the video's audio into folder. check(info) runs before the download starts (it can
    raise to stop, e.g. when a start / end time doesn't fit the video).

    Raises ValueError (bad URL, private video, ...) or YoutubeCancelled.
    """
    try:
        with yt_dlp.YoutubeDL(_options(folder, on_progress, should_cancel)) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("_type") == "playlist":
                raise ValueError("This is a playlist link: use the link of a single video.")
            if check:
                check(_info(info))
            if should_cancel and should_cancel():
                raise YoutubeCancelled()
            info = ydl.process_ie_result(info, download=True)
    except DownloadCancelled:
        raise YoutubeCancelled() from None
    except DownloadError as e:
        if should_cancel and should_cancel():
            raise YoutubeCancelled() from None
        raise ValueError(_clean_error(e)) from None
    downloads = info.get("requested_downloads") or []
    file = Path(downloads[0]["filepath"]) if downloads else None
    if file is None or not file.is_file():
        raise ValueError("The download finished but no audio file was found.")
    return DownloadedAudio(file, _info(info))


def _info(info: dict) -> VideoInfo:
    duration = info.get("duration")
    return VideoInfo(title=str(info.get("title") or "YouTube video"), duration_sec=float(duration) if duration else None)


def _clean_error(error: DownloadError) -> str:
    """yt-dlp's message without its "ERROR: [youtube] id:" prefix, plus the update hint where it may help."""
    text = str(error).removeprefix("ERROR: ").strip()
    text = re.sub(r"^\[[^\]]+\]\s*([\w-]+:\s)?", "", text)  # "[youtube] <id>: " / "[generic] "
    lowered = text.lower()
    if not any(s in lowered for s in ("private", "unavailable", "not a valid url", "unsupported url", "removed")):
        text += "\n" + UPDATE_HINT
    return text
