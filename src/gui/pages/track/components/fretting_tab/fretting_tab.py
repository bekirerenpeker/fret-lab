from nicegui import run, ui

from core.actions.fretting import (
    calculate_fretting,
    fretting_file,
    fretting_out_of_date,
    fretting_view,
    load_fretting,
)
from core.actions.quantize import load_quantized
from core.actions.region import get_regions, set_region_settings
from core.actions.rhythm import load_rhythm
from core.fretting.settings import FRETTING_SETTINGS_KEY
from core.models.track import Track
from gui import state
from gui.pages.track.components.audio_tab.audio_view import AudioView
from gui.pages.track.components.audio_tab.channel_lane import ChannelLane
from gui.pages.track.components.fretting_tab.fretting_sidebar import FrettingSidebar
from gui.pages.track.components.fretting_tab.tab_roll import TabRoll
from gui.pages.track.components.rhythm_tab.beat_lines import BeatLines

LANE_HEIGHT = 40


class FrettingTab(ui.column):
    """The fretting (string + fret of every note) as a tab roll on the beat / bar grid, thin waveform lanes
    below, player with a synth that rings like a guitar and the metronome. Bars that are hard to play are
    tinted red. On the right: the setup used and each region's preferences. Above: a notice when the inputs
    changed since it was calculated, with "Calculate again" (the last-used setup).

    Built the first time the tab is opened. show() runs every time it is opened (or the fretting was
    calculated again): it shows a message until there are quantized notes / a fretting, and loads the
    fretting again when its file changed.
    """

    def __init__(self, track: Track) -> None:
        super().__init__()
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._view: AudioView | None = None
        self._roll: TabRoll | None = None
        self._lines: BeatLines | None = None
        self._sidebar: FrettingSidebar | None = None
        self._notice: ui.row | None = None
        self._again_button: ui.button | None = None
        self._again_spinner: ui.spinner | None = None
        self._shown_version: int | None = None  # mtime of the fretting file shown
        self._message: str | None = None  # which message is shown

    def show(self) -> None:
        project_folder = state.project_folder
        if project_folder is None:
            return
        self.built = True
        track_id = self.track.guid
        rhythm = load_rhythm(project_folder, track_id)
        if rhythm is None or load_quantized(project_folder, track_id) is None:
            self._show_message("quantized")
            return
        file = fretting_file(project_folder, track_id)
        fretting = load_fretting(project_folder, track_id)
        if fretting is None:
            self._show_message("fretting")
            return
        if self._view is None:
            self.clear()
            self._message = None
            self._shown_version = None
            with self:
                self._build()
        assert self._view is not None and self._roll is not None and self._lines is not None
        assert self._sidebar is not None
        regions = get_regions(self.track, project_folder)
        self._view.set_regions(regions)
        self._sidebar.show(regions, fretting.setup, (fretting.moved, fretting.merged))
        self._lines.set_rhythm(rhythm)
        self._view.set_metronome_beats(rhythm.beats, rhythm.downbeats)
        version = file.stat().st_mtime_ns
        if version != self._shown_version:
            view = fretting_view(fretting, rhythm)
            self._roll.set_fretting(fretting.setup.tuning, fretting.setup.capo, fretting.setup.max_fret, view)
            self._view.set_synth_notes(view["synth"])
            self._lines.set_problems(view["problems"])
            self._shown_version = version
        self._update_notice()

    def _update_notice(self) -> None:
        if self._notice is not None and state.project_folder is not None:
            self._notice.set_visibility(fretting_out_of_date(state.project_folder, self.track.guid))

    async def _preferences_changed(self, region_guid: str, settings: dict) -> None:
        assert state.project_folder is not None
        try:
            set_region_settings(state.project_folder, self.track.guid, region_guid, FRETTING_SETTINGS_KEY, settings)
        except ValueError as e:
            ui.notify(str(e), type="warning")
            return
        self._update_notice()

    async def _calculate_again(self) -> None:
        """Calculate again with the setup it was last calculated with (no dialog)."""
        project_folder = state.project_folder
        fretting = load_fretting(project_folder, self.track.guid) if project_folder else None
        if fretting is None or self._again_button is None or self._again_spinner is None:
            return
        button, spinner = self._again_button, self._again_spinner
        button.set_enabled(False)
        spinner.set_visibility(True)
        try:
            await run.io_bound(calculate_fretting, project_folder, self.track.guid, fretting.setup)
        except Exception as e:  # no quantized notes any more, ...
            ui.notify(f"Could not calculate the fretting: {e or type(e).__name__}", type="negative")
            return
        finally:
            button.set_enabled(True)
            spinner.set_visibility(False)
        ui.notify("Fretting calculated", type="positive")
        self.show()

    def _show_message(self, which: str) -> None:
        if self._message == which:
            return
        self.clear()
        self._view = self._roll = self._lines = self._sidebar = self._notice = None
        self._shown_version = None
        self._message = which
        with self, ui.column().classes("w-full items-center mt-12 gap-2 text-grey-7"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("tune", size="md")
                if which == "quantized":
                    ui.label("No quantized notes yet: the fretting is calculated from them.")
                else:
                    ui.label('No fretting yet: use "Calculate fretting…" in the track menu (top right).')
            if which == "quantized":
                ui.label("Calculate the notes and the rhythm (track menu), then open the Quantized tab.").classes(
                    "text-sm"
                )

    def _build(self) -> None:
        track = self.track
        with ui.row().classes(
            "w-full items-center no-wrap gap-2 px-3 py-1 rounded bg-amber-1 text-amber-10 text-sm"
        ) as self._notice:
            ui.icon("update", size="sm")
            ui.label("The quantized notes or settings changed since this was calculated.")
            ui.space()
            self._again_spinner = ui.spinner(size="sm")
            self._again_spinner.set_visibility(False)
            self._again_button = ui.button("Calculate again", on_click=self._calculate_again).props(
                "flat dense no-caps color=amber-10"
            )
        self._notice.set_visibility(False)
        with ui.row().classes("w-full no-wrap items-start gap-4"):
            with (
                AudioView(track, synth=True, metronome=True).classes("flex-1 min-w-0") as view,
                BeatLines(track.audio.duration_sec) as lines,
                ui.column().classes("w-full gap-1"),
            ):
                self._roll = TabRoll(track.audio.duration_sec)
                for channel in range(track.audio.channels):
                    ChannelLane(track, channel, height=LANE_HEIGHT, on_mute_change=view.set_muted)
            self._sidebar = FrettingSidebar(on_region_change=self._preferences_changed)
        self._view = view
        self._lines = lines
