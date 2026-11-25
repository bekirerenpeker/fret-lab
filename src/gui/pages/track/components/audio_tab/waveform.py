from functools import lru_cache

import numpy as np
from nicegui import ui

from core.actions.track import get_track_audio_file
from core.audio import compute_peaks
from core.models.track import Track
from gui import state


@lru_cache(maxsize=8)
def _peaks_as_ints(wav_file: str, modified: float) -> list[tuple[list[int], list[int]]]:
    """Peaks per channel scaled to -127..127 ints (small to send to the browser).

    Cached per file + modification time, so all channels and re-opened pages
    reuse one computation, and an edited WAV gets recomputed.
    """
    return [
        (
            np.round(mins * 127).astype(int).tolist(),
            np.round(maxs * 127).astype(int).tolist(),
        )
        for mins, maxs in compute_peaks(wav_file)
    ]


class Waveform(ui.element, component="waveform.js"):
    """Waveform of one channel of a track, with the playhead line at the center.

    time:  seconds at the center line
    zoom:  1 = whole track fits the width, 2 = half of it, ...
    Inside an AudioView, time and zoom come from the AudioView instead.
    """

    def __init__(
        self,
        track: Track,
        channel: int,
        time: float = 0.0,
        zoom: float = 1.0,
        height: int = 120,
    ) -> None:
        super().__init__()
        assert state.project_folder is not None
        wav_file = get_track_audio_file(state.project_folder, track)
        mins, maxs = _peaks_as_ints(str(wav_file), wav_file.stat().st_mtime)[channel]
        self._props["mins"] = mins
        self._props["maxs"] = maxs
        self._props["duration"] = track.audio.duration_sec
        self._props["time"] = time
        self._props["zoom"] = zoom
        self._props["height"] = height

    def set_view(self, time: float, zoom: float) -> None:
        """Change what part of the track is shown (only when not inside an AudioView)."""
        self._props["time"] = time
        self._props["zoom"] = zoom
