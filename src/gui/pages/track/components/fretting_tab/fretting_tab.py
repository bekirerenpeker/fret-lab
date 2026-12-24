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
from gui.pages.track.components.part_picker import PartPicker
from gui.pages.track.components.fretting_tab.tab_roll import TabRoll
from gui.pages.track.components.rhythm_tab.beat_lines import BeatLines
from gui.pages.track.components.track_actions import EMPTY_CLASSES, TrackActions, action_button, input_buttons, missing_inputs

LANE_HEIGHT = 40


class FrettingTab(ui.column):
    """The fretting (string + fret of every note) of one part as a tab roll on the beat / bar grid, thin waveform lanes
    below, player with a synth that rings like a guitar and the metronome. Bars that are hard to play are
    tinted red. On the right: the setup used and each region's preferences. Above: a notice when the inputs
    changed since it was calculated, with "Calculate again" (the part's last-used setup). At the top, the Part
    dropdown (when there are several parts).

    Built the first time the tab is opened. show() runs every time it is opened (or the fretting was
    calculated again, or another part picked): it shows a message until there are quantized notes / a
    fretting, and loads the fretting again when its file (or the part) changed.
    """

    def __init__(self, track: Track, actions: TrackActions | None = None) -> None:
        super().__init__()
        self.actions = actions  # the empty tab's buttons (the track menu's dialogs)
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
        self._shown: tuple[str, int] | None = None  # (part id, mtime of the fretting file) shown
        self._message: str | None = None  # which message is shown
        self._part_id: str | None = None  # the part shown
        with self:
            self._picker = PartPicker(track.guid, self.show)
            self._body = ui.column().classes("w-full gap-2")

    def show(self) -> None:
        project_folder = state.project_folder
        if project_folder is None:
            return
        self.built = True
        track_id = self.track.guid
        part, for_part = self._picker.update(project_folder)
        rhythm = load_rhythm(project_folder, track_id)
        if rhythm is None or load_quantized(project_folder, track_id) is None:
            self._show_message("quantized")
            return
        if part is None:
            self._show_message("off")
            return
        self._part_id = part.id
        file = fretting_file(project_folder, track_id, part.id)
        fretting = load_fretting(project_folder, track_id, part.id)
        if fretting is None:
            self._show_message("fretting", for_part)
            return
        if self._view is None:
            self._body.clear()
            self._message = None
            self._shown = None
            with self._body:
                self._build()
        assert self._view is not None and self._roll is not None and self._lines is not None
        assert self._sidebar is not None
        regions = get_regions(self.track, project_folder)
        self._view.set_regions(regions)
        self._sidebar.show(regions, fretting.setup, (fretting.moved, fretting.merged), (fretting.harmonics, fretting.artificial_harmonics))
        self._lines.set_rhythm(rhythm)
        self._view.set_metronome_beats(rhythm.beats, rhythm.downbeats)
        shown = (part.id, file.stat().st_mtime_ns)
        if shown != self._shown:
            view = fretting_view(fretting, rhythm)
            self._roll.set_fretting(fretting.setup.tuning, fretting.setup.capo, fretting.setup.max_fret, view)
            self._view.set_synth_notes(view["synth"])
            self._lines.set_problems(view["problems"])
            self._shown = shown
        self._update_notice()

    def _update_notice(self) -> None:
        if self._notice is not None and state.project_folder is not None and self._part_id is not None:
            self._notice.set_visibility(fretting_out_of_date(state.project_folder, self.track.guid, self._part_id))

    async def _preferences_changed(self, region_guid: str, settings: dict) -> None:
        assert state.project_folder is not None
        try:
            set_region_settings(state.project_folder, self.track.guid, region_guid, FRETTING_SETTINGS_KEY, settings)
        except ValueError as e:
            ui.notify(str(e), type="warning")
            return
        self._update_notice()

    async def _calculate_again(self) -> None:
        """Calculate the shown part again with the setup it was last calculated with (no dialog)."""
        project_folder, part_id = state.project_folder, self._part_id
        fretting = load_fretting(project_folder, self.track.guid, part_id) if project_folder and part_id else None
        if fretting is None or self._again_button is None or self._again_spinner is None:
            return
        button, spinner = self._again_button, self._again_spinner
        button.set_enabled(False)
        spinner.set_visibility(True)
        try:
            await run.io_bound(calculate_fretting, project_folder, self.track.guid, fretting.setup, part_id)
        except Exception as e:  # no quantized notes any more, ...
            ui.notify(f"Could not calculate the fretting: {e or type(e).__name__}", type="negative")
            return
        finally:
            button.set_enabled(True)
            spinner.set_visibility(False)
        ui.notify("Fretting calculated", type="positive")
        self.show()

    def _show_message(self, which: str, for_part: str = "") -> None:
        key = which + for_part + (str(missing_inputs(self.track)) if which == "quantized" else "")
        if self._message == key:
            return
        self._body.clear()
        self._view = self._roll = self._lines = self._sidebar = self._notice = None
        self._shown = None
        self._message = key
        with self._body, ui.column().classes(EMPTY_CLASSES):
            with ui.row().classes("items-center gap-2"):
                ui.icon("tune", size="md")
                if which == "quantized":
                    ui.label("No quantized notes yet: the fretting is calculated from them.")
                elif which == "off":
                    ui.label("Every part is switched off: switch one on in the Quantized tab.")
                else:
                    ui.label(f"No fretting{for_part} yet.")
            if which == "quantized":
                ui.label("It needs the notes and the rhythm.").classes("text-sm")
                input_buttons(self.track, self.actions)
            elif which != "off" and self.actions:
                action_button("Calculate fretting…", "tune", self.actions.calculate_fretting)

    def _build(self) -> None:
        track = self.track
        with ui.row().classes(
            "w-full items-center no-wrap gap-2 px-3 py-1 rounded bg-warn-bg text-warn text-sm"
        ) as self._notice:
            ui.icon("update", size="sm")
            ui.label("The quantized notes or settings changed since this was calculated.")
            ui.space()
            self._again_spinner = ui.spinner(size="sm")
            self._again_spinner.set_visibility(False)
            self._again_button = ui.button("Calculate again", on_click=self._calculate_again).props(
                "flat dense no-caps color=warn"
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
