from nicegui import ui

from core.actions.rhythm import load_rhythm
from core.models.track import Track
from gui import state
from gui.pages.track.components.audio_tab.audio_view import AudioView
from gui.pages.track.components.audio_tab.channel_lane import ChannelLane
from gui.pages.track.components.rhythm_tab.beat_lines import BeatLines
from gui.pages.track.components.track_actions import EMPTY_CLASSES, TrackActions, action_button, input_buttons, missing_inputs


class RhythmTab(ui.column):
    """The lanes with beat / bar lines and bar numbers, an info line, and the player.

    Built the first time the tab is opened (so its audio only loads when needed). show() runs every
    time the tab is opened or the rhythm was calculated again, and shows the saved rhythm.
    """

    def __init__(self, track: Track, actions: TrackActions | None = None) -> None:
        super().__init__()
        self.actions = actions  # the empty tab's buttons (the track menu's dialogs)
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._lines: BeatLines | None = None  # the view is there (not the "calculate first" message)
        self._view: AudioView | None = None

    def show(self) -> None:
        project_folder = state.project_folder
        if project_folder is None:
            return
        self.built = True
        rhythm = load_rhythm(project_folder, self.track.guid)
        if rhythm is None:
            if self._lines is not None or not list(self):  # first time, or the rhythm was deleted meanwhile
                self._show_message()
            return
        if self._lines is None:
            self.clear()
            with self:
                self._build()
        assert self._lines is not None and self._view is not None
        self._lines.set_rhythm(rhythm)
        self._view.set_metronome_beats(rhythm.beats, rhythm.downbeats)

    def _show_message(self) -> None:
        self.clear()
        self._lines = None
        self._view = None
        with self, ui.column().classes(EMPTY_CLASSES):
            with ui.row().classes("items-center gap-2"):
                ui.icon("timer", size="md")
                ui.label("No rhythm yet.")
            if self.actions:
                action_button("Calculate rhythm…", "timer", self.actions.calculate_rhythm)

    def _build(self) -> None:
        track = self.track
        with (
            AudioView(track, metronome=True).classes("w-full") as view,
            BeatLines(track.audio.duration_sec) as lines,
            ui.column().classes("w-full gap-2"),
        ):
            for channel in range(track.audio.channels):
                ChannelLane(track, channel, on_mute_change=view.set_muted)
        self._lines = lines
        self._view = view
