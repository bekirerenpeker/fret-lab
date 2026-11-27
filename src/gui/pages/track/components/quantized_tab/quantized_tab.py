from nicegui import run, ui

from core.actions.notes import has_raw, update_notes
from core.actions.quantize import bar_fit_seconds, quantized_seconds, update_quantized
from core.actions.region import get_regions, set_region_settings
from core.actions.rhythm import load_rhythm
from core.models.track import Track
from core.quantize.settings import QUANTIZE_SETTINGS_KEY
from gui import state
from gui.pages.track.components.audio_tab.audio_view import AudioView
from gui.pages.track.components.audio_tab.channel_lane import ChannelLane
from gui.pages.track.components.notes_tab.piano_roll import PianoRoll
from gui.pages.track.components.quantized_tab.quantized_sidebar import QuantizedSidebar
from gui.pages.track.components.rhythm_tab.beat_lines import BeatLines

LANE_HEIGHT = 40


def _update(project_folder: str, track_id: str) -> tuple[list[float], list[float]] | None:
    """Notes brought up to date, quantized and saved; returns (flat notes, flat bar fit) in seconds."""
    update_notes(project_folder, track_id)  # regions may have been moved / changed since the notes tab
    quantized = update_quantized(project_folder, track_id)
    rhythm = load_rhythm(project_folder, track_id)
    if quantized is None or rhythm is None:
        return None
    return quantized_seconds(quantized, rhythm), bar_fit_seconds(quantized, rhythm)


class QuantizedTab(ui.column):
    """The quantized notes as a piano roll on the beat / bar grid, thin lanes below, player with synth and
    metronome, each region's quantize settings on the right. Bars that fit the grid badly are tinted.

    Built the first time the tab is opened (so its audio only loads when needed). show() runs every
    time the tab is opened or the notes / rhythm were calculated again, and quantizes again.
    """

    def __init__(self, track: Track) -> None:
        super().__init__()
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._view: AudioView | None = None  # the view is there (not the "calculate first" message)
        self._roll: PianoRoll | None = None
        self._lines: BeatLines | None = None
        self._sidebar: QuantizedSidebar | None = None
        self._message: tuple[bool, bool] | None = None  # (notes missing, rhythm missing) shown
        self._busy = False  # a recalculation is running
        self._again = False  # something changed while it ran: run once more after it

    async def show(self) -> None:
        project_folder = state.project_folder
        if project_folder is None:
            return
        self.built = True
        rhythm = load_rhythm(project_folder, self.track.guid)
        missing = (not has_raw(project_folder, self.track.guid), rhythm is None)
        if any(missing):
            if self._message != missing:
                self._show_message(*missing)
            return
        assert rhythm is not None
        if self._view is None:
            self.clear()
            self._message = None
            with self:
                self._build()
        assert self._view is not None and self._lines is not None and self._sidebar is not None
        regions = get_regions(self.track, project_folder)
        self._view.set_regions(regions)
        self._sidebar.show(regions)
        self._lines.set_rhythm(rhythm)
        self._view.set_metronome_beats(rhythm.beats, rhythm.downbeats)
        await self._recalculate()

    async def _settings_changed(self, region_guid: str, settings: dict) -> None:
        assert state.project_folder is not None
        try:
            set_region_settings(state.project_folder, self.track.guid, region_guid, QUANTIZE_SETTINGS_KEY, settings)
        except ValueError as e:
            ui.notify(str(e), type="warning")
            return
        await self._recalculate()

    async def _recalculate(self) -> None:
        """Quantize again in the background and show it.

        One at a time (they write the same files); changes made meanwhile trigger one more run,
        and only the result of the last run is shown.
        """
        if self._busy:
            self._again = True
            return
        self._busy = True
        try:
            while True:
                self._again = False
                result = await run.io_bound(_update, state.project_folder, self.track.guid)
                if not self._again:
                    break
        except Exception as e:
            ui.notify(f"Could not quantize the notes: {e}", type="negative", multi_line=True)
            return
        finally:
            self._busy = False
        if result is None or self._roll is None or self._view is None or self._lines is None:
            return
        notes, bar_fit = result
        self._roll.set_notes(notes)
        self._view.set_synth_notes(notes)
        self._lines.set_bar_fit(bar_fit)

    def _show_message(self, notes_missing: bool, rhythm_missing: bool) -> None:
        self.clear()
        self._view = self._roll = self._lines = self._sidebar = None
        self._message = (notes_missing, rhythm_missing)
        with self, ui.column().classes("w-full items-center mt-12 gap-2 text-grey-7"):
            if notes_missing:
                with ui.row().classes("items-center gap-2"):
                    ui.icon("piano", size="md")
                    ui.label('No notes yet: use "Calculate notes…" in the track menu (top right).')
            if rhythm_missing:
                with ui.row().classes("items-center gap-2"):
                    ui.icon("timer", size="md")
                    ui.label('No rhythm yet: use "Calculate rhythm…" in the track menu (top right).')
            ui.label("Both are needed to place the notes in bars and beats.").classes("text-sm")

    def _build(self) -> None:
        track = self.track
        with ui.row().classes("w-full no-wrap items-start gap-4"):
            with (
                AudioView(track, synth=True, metronome=True).classes("flex-1 min-w-0") as view,
                BeatLines(track.audio.duration_sec) as lines,
                ui.column().classes("w-full gap-1"),
            ):
                self._roll = PianoRoll(track.audio.duration_sec)
                for channel in range(track.audio.channels):
                    ChannelLane(track, channel, height=LANE_HEIGHT, on_mute_change=view.set_muted)
            self._sidebar = QuantizedSidebar(on_region_change=self._settings_changed)
        self._view = view
        self._lines = lines
