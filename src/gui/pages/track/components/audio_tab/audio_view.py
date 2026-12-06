from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app, ui

from core.actions.region import flatten_regions
from core.actions.track import get_track_audio_file, load_track_metadata, track_exists
from core.models.region import Region
from core.models.track import Track
from gui import state

SPESSASYNTH_FOLDER = Path(__file__).resolve().parents[4] / "static" / "spessasynth"  # gui/static/spessasynth
app.add_static_files("/spessasynth", SPESSASYNTH_FOLDER)
SOUNDFONT_FOLDER = Path(__file__).resolve().parents[4] / "static" / "soundfont"  # GeneralUser GS, for the synth
app.add_static_files("/soundfont", SOUNDFONT_FOLDER)
INSTRUMENT_KEY = "synth_instrument"  # in app.storage.general: the synth's General MIDI program, app-wide
SPEED_KEY = "playback_speed"  # in app.storage.general: the players' speed, app-wide


@app.get("/track-audio/{track_id}")
def _track_audio(track_id: str) -> FileResponse:
    """Serves a track's WAV from the currently open project (used for playback)."""
    if state.project_folder is None or not track_exists(state.project_folder, track_id):
        raise HTTPException(status_code=404, detail="Track not found")
    track = load_track_metadata(state.project_folder, track_id)
    return FileResponse(
        get_track_audio_file(state.project_folder, track), media_type="audio/wav"
    )


class AudioView(ui.element, component="audio_view.js"):
    """Wrapper that keeps its lanes in sync: one shared time (center line) + zoom.

    Pan: drag with the left mouse button. Zoom: mouse wheel.
    Below the lanes: play/pause button and a time slider, synced with the same time.
    Playback runs in the browser (Web Audio); each channel can be muted. A speed control slows the audio track and
    the synth down (pitch kept), live.
    Put ChannelLanes (or Waveforms) inside it with `with AudioView(track): ...`.
    """

    def __init__(
        self,
        track: Track,
        time: float = 0.0,
        zoom: float = 1.0,
        min_visible: float = 1.0,
        regions: list[Region] | None = None,
        synth: bool = False,
        metronome: bool = False,
    ) -> None:
        super().__init__()
        self._props["duration"] = track.audio.duration_sec
        self._props["initial_time"] = time
        self._props["initial_zoom"] = zoom
        self._props["min_visible"] = min_visible
        self._props["audio_url"] = f"/track-audio/{track.guid}"
        self._props["channels"] = track.audio.channels
        self._props["initial_speed"] = app.storage.general.get(SPEED_KEY, 1.0)
        self.on("speed", lambda e: app.storage.general.update({SPEED_KEY: float(e.args)}))
        self._props["synth_enabled"] = synth  # show the audio / synth toggle (notes tab)
        self._props["synth_notes"] = []
        self._props["initial_instrument"] = app.storage.general.get(INSTRUMENT_KEY)
        self.on("instrument", lambda e: app.storage.general.update({INSTRUMENT_KEY: int(e.args)}))
        self._props["metronome_enabled"] = metronome  # show the metronome toggle + volume (rhythm tab)
        self._props["click_beats"] = []
        self._props["click_downbeats"] = []
        self.set_regions(regions or [])

    def set_regions(self, regions: list[Region]) -> None:
        """Regions to overlay (topmost first); only the winning one shows at each moment."""
        self._props["segments"] = [
            {"start": start, "end": end, "color": region.color}
            for start, end, region in flatten_regions(regions)
        ]

    def set_synth_notes(self, flat_notes: list[float]) -> None:
        """Notes for the synth, flat: [start_sec, end_sec, pitch, velocity, ...] (played by the browser's synth)."""
        self._props["synth_notes"] = flat_notes

    def set_metronome_beats(self, beats: list[float], downbeats: list[float]) -> None:
        """Where the metronome clicks (seconds); the downbeats get the higher click (scheduled live in the browser)."""
        self._props["click_beats"] = beats
        self._props["click_downbeats"] = downbeats

    async def get_time(self) -> float:
        """The current time (seconds at the center line / playhead), asked from the browser."""
        return float(await self.run_method("getTime"))

    def set_muted(self, channel: int, muted: bool) -> None:
        """Mute / unmute one channel of the playback."""
        self.run_method("setMuted", channel, muted)
