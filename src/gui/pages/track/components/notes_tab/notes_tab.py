from nicegui import run, ui

from core.actions.notes import (
    has_raw,
    load_generation,
    load_cleanup,
    notes_model,
    save_cleanup_filter,
    set_region_note_settings,
    update_notes,
)
from core.actions.region import get_regions
from core.notes.instruments import set_instruments_on
from core.models.track import Track
from gui import state
from gui.pages.track.components.audio_tab.audio_view import AudioView
from gui.pages.track.components.audio_tab.channel_lane import ChannelLane
from gui.pages.track.components.notes_tab.notes_sidebar import NotesSidebar
from gui.pages.track.components.notes_tab.piano_roll import PianoRoll, flat_notes
from gui.pages.track.components.track_actions import EMPTY_CLASSES, TrackActions, action_button, input_buttons, missing_inputs

LANE_HEIGHT = 40


class NotesTab(ui.column):
    """Piano roll + thin lanes + player (audio track or synth) on one shared view, note settings on the right.

    Built the first time the tab is opened (so its audio only loads when needed).
    show() runs every time the tab is opened or the notes were calculated again: regions that
    changed meanwhile (settings, or moved in the audio tab) get their notes calculated again.
    """

    def __init__(self, track: Track, actions: TrackActions | None = None) -> None:
        super().__init__()
        self.actions = actions  # the empty tab's buttons (the track menu's dialogs)
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._has_view = False  # the piano roll view is there (not the "calculate first" message)
        self._view: AudioView | None = None
        self._roll: PianoRoll | None = None
        self._sidebar: NotesSidebar | None = None
        self._busy = False  # a recalculation is running
        self._again = False  # something changed while it ran: run once more after it

    async def show(self) -> None:
        project_folder = state.project_folder
        if project_folder is None:
            return
        self.built = True
        if not has_raw(project_folder, self.track.guid):
            if self._has_view or not list(self):  # first time, or the notes were deleted meanwhile
                self._show_message()
            return
        regions = get_regions(self.track, project_folder)
        if not self._has_view:
            self.clear()
            with self:
                self._build()
        assert self._view is not None and self._sidebar is not None
        self._view.set_regions(regions)
        model = notes_model(project_folder, self.track.guid)
        assert model is not None
        generation = load_generation(project_folder, self.track.guid).get(model.id, {})
        self._sidebar.show(regions, load_cleanup(project_folder, self.track.guid), model, generation)
        await self._recalculate()

    async def _settings_changed(self, region_guid: str, settings: dict) -> None:
        assert state.project_folder is not None and self._sidebar is not None
        try:
            set_region_note_settings(
                state.project_folder, self.track.guid, region_guid, self._sidebar.model, settings
            )
        except ValueError as e:
            ui.notify(str(e), type="warning")
            return
        await self._recalculate()

    async def _instruments_changed(self, names: list[str], on: bool) -> None:
        assert state.project_folder is not None
        set_instruments_on(state.project_folder, self.track.guid, names, on)
        await self._recalculate()

    async def _cleanup_changed(self, filter_id: str, settings: dict) -> None:
        assert state.project_folder is not None
        save_cleanup_filter(state.project_folder, self.track.guid, filter_id, settings)
        await self._recalculate()

    async def _recalculate(self) -> None:
        """Bring the notes up to date in the background and show them.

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
                notes = await run.io_bound(update_notes, state.project_folder, self.track.guid)
                if not self._again:
                    break
        except Exception as e:
            ui.notify(f"Could not update the notes: {e}", type="negative", multi_line=True)
            return
        finally:
            self._busy = False
            if self._sidebar is not None:
                self._sidebar.updating = False
        if self._roll is not None and self._view is not None and self._sidebar is not None and notes is not None:
            flat = flat_notes(notes.notes)
            self._roll.set_notes(flat)
            self._roll.set_instruments(notes.notes, notes.instruments)
            self._view.set_synth_notes(flat)
            self._sidebar.set_instruments(notes.instruments)

    def _show_message(self) -> None:
        self.clear()
        self._has_view = False
        with self, ui.column().classes(EMPTY_CLASSES):
            with ui.row().classes("items-center gap-2"):
                ui.icon("piano", size="md")
                ui.label("No notes yet.")
            if self.actions:
                action_button("Calculate notes…", "piano", self.actions.calculate_notes)

    def _build(self) -> None:
        track = self.track
        with ui.row().classes("w-full no-wrap items-start gap-4"):
            with (
                AudioView(track, synth=True).classes("flex-1 min-w-0") as view,
                ui.column().classes("w-full gap-1"),
            ):
                self._roll = PianoRoll(track.audio.duration_sec)
                for channel in range(track.audio.channels):
                    ChannelLane(track, channel, height=LANE_HEIGHT, on_mute_change=view.set_muted)
            self._sidebar = NotesSidebar(
                on_region_change=self._settings_changed,
                on_cleanup_change=self._cleanup_changed,
                on_instruments_change=self._instruments_changed,
            )
        self._view = view
        self._has_view = True
