from nicegui import run, ui

from core.actions.notes import has_raw, update_notes
from core.actions.quantize import (
    bar_fit_seconds,
    load_marks,
    load_parts_setup,
    paint_marks,
    parts_summary,
    quantized_seconds,
    save_parts_setup,
    set_marks_enabled,
    update_quantized,
)
from core.actions.region import get_regions, set_region_settings
from core.actions.rhythm import load_rhythm
from core.models.track import Track
from core.quantize.marks import HARMONICS, HIDDEN
from core.quantize.parts import PartsSetup
from core.quantize.settings import QUANTIZE_SETTINGS_KEY
from gui import state
from gui.pages.track.components.audio_tab.audio_view import AudioView
from gui.pages.track.components.audio_tab.channel_lane import ChannelLane
from gui.pages.track.components.notes_tab.piano_roll import PianoRoll
from gui.pages.track.components.quantized_tab.quantized_sidebar import QuantizedSidebar
from gui.pages.track.components.rhythm_tab.beat_lines import BeatLines
from gui.pages.track.components.track_actions import EMPTY_CLASSES, TrackActions, action_button, go_button, inputs_ready

LANE_HEIGHT = 40


def _update(
    project_folder: str, track_id: str
) -> tuple[list[float], list[int], list[float], list[float], list[dict], list[int], list[int]] | None:
    """Notes brought up to date, quantized, split into parts (with stroke directions) and saved; returns (flat
    notes of the enabled parts, each note's part index, flat strokes, flat bar fit) in seconds, the parts
    (parts_summary) and per note whether it is marked as a harmonic / hidden."""
    update_notes(project_folder, track_id)  # regions may have been moved / changed since the notes tab
    quantized = update_quantized(project_folder, track_id)
    rhythm = load_rhythm(project_folder, track_id)
    if quantized is None or rhythm is None:
        return None
    notes, note_parts, strokes, harmonics, hidden = quantized_seconds(quantized, rhythm)
    return notes, note_parts, strokes, bar_fit_seconds(quantized, rhythm), parts_summary(quantized), harmonics, hidden


class QuantizedTab(ui.column):
    """The quantized notes as a piano roll on the beat / bar grid, thin lanes below, player with synth and
    metronome, the split into parts and each region's quantize settings on the right. Bars that fit the grid badly are tinted.

    Built the first time the tab is opened (so its audio only loads when needed). show() runs every
    time the tab is opened or the notes / rhythm were calculated again, and quantizes again.
    """

    def __init__(self, track: Track, actions: TrackActions | None = None) -> None:
        super().__init__()
        self.actions = actions  # the empty tab's buttons (the track menu's dialogs)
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
        self._notes: list[float] = []  # flat notes of the last quantizing (shown)
        self._hidden: list[int] = []  # per note: hidden (0/1)
        self._hiding = True  # hidden notes are left out (and silent)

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
        self._hiding = load_marks(project_folder, self.track.guid, HIDDEN).enabled
        self._sidebar.show(
            regions,
            load_parts_setup(project_folder, self.track.guid),
            load_marks(project_folder, self.track.guid, HARMONICS).enabled,
            self._hiding,
        )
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

    async def _parts_changed(self, setup: PartsSetup) -> None:
        assert state.project_folder is not None
        save_parts_setup(state.project_folder, self.track.guid, setup)
        await self._recalculate()

    async def _paint_marks(self, kind: str, on: bool, notes: list[tuple[float, int]]) -> None:
        assert state.project_folder is not None
        await run.io_bound(paint_marks, state.project_folder, self.track.guid, kind, notes, on)
        await self._recalculate()

    def _marks_switched(self, kind: str, enabled: bool) -> None:
        assert state.project_folder is not None
        set_marks_enabled(state.project_folder, self.track.guid, kind, enabled)
        if kind == HIDDEN:
            self._hiding = enabled
            self._update_synth()

    def _update_synth(self) -> None:
        """The synth plays the notes shown, without the hidden ones while hiding is on."""
        if self._view is None:
            return
        notes = self._notes
        if self._hiding:
            notes = [v for k, v in enumerate(notes) if not self._hidden[k // 4]]
        self._view.set_synth_notes(notes)

    async def _recalculate(self) -> None:
        """Quantize again in the background and show it.

        One at a time (they write the same files); changes made meanwhile trigger one more run,
        and only the result of the last run is shown.
        """
        if self._busy:
            self._again = True
            return
        self._busy = True
        if self._sidebar is not None:
            self._sidebar.updating = True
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
            if self._sidebar is not None:
                self._sidebar.updating = False
        if result is None or self._roll is None or self._view is None or self._lines is None or self._sidebar is None:
            return
        notes, note_parts, strokes, bar_fit, parts, harmonics, hidden = result
        self._roll.set_notes(notes)
        self._roll.set_harmonics(harmonics)
        self._roll.set_hidden(hidden)
        self._sidebar.set_mark_counts(sum(harmonics), sum(hidden))
        self._roll.set_strokes(strokes)
        groups = [{"name": p["name"], "color": p["color"]} for p in parts] if len(parts) > 1 else []
        self._roll.set_groups(groups, note_parts if groups else [])
        self._sidebar.set_parts(parts)
        self._notes, self._hidden = notes, hidden
        self._update_synth()
        self._lines.set_bar_fit(bar_fit)

    def _show_message(self, notes_missing: bool, rhythm_missing: bool) -> None:
        self.clear()
        self._view = self._roll = self._lines = self._sidebar = None
        self._message = (notes_missing, rhythm_missing)
        with self, ui.column().classes(EMPTY_CLASSES):
            missing = " and ".join(name for name, gone in (("notes", notes_missing), ("rhythm", rhythm_missing)) if gone)
            with ui.row().classes("items-center gap-2"):
                ui.icon("piano" if notes_missing else "timer", size="md")
                ui.label(f"No {missing} yet.")
            ui.label("Both are needed to place the notes in bars and beats.").classes("text-sm")
            with ui.row().classes("items-center gap-2"):
                if notes_missing:
                    go_button(self.actions, "Notes")
                if rhythm_missing:
                    go_button(self.actions, "Rhythm")

    def _build(self) -> None:
        track = self.track
        with ui.row().classes("w-full no-wrap items-start gap-4"):
            with (
                AudioView(track, synth=True, metronome=True).classes("flex-1 min-w-0") as view,
                BeatLines(track.audio.duration_sec) as lines,
                ui.column().classes("w-full gap-1"),
            ):
                self._roll = PianoRoll(track.audio.duration_sec)
                self._roll.edit_marks(self._paint_marks)
                for channel in range(track.audio.channels):
                    ChannelLane(track, channel, height=LANE_HEIGHT, on_mute_change=view.set_muted)
            self._sidebar = QuantizedSidebar(
                on_region_change=self._settings_changed,
                on_parts_change=self._parts_changed,
                on_marks_change=self._marks_switched,
            )
        self._view = view
        self._lines = lines
