"""The track's calculate / generate actions (the same dialogs as the track menu), for the buttons in the tabs
that have nothing to show yet: an empty tab offers the step that fills it, or the steps it needs first."""

from collections.abc import Callable
from dataclasses import dataclass

from nicegui import ui

from core.actions.notes import has_raw
from core.actions.rhythm import load_rhythm
from core.models.track import Track
from gui import state

Action = Callable[[], object]


@dataclass
class TrackActions:
    calculate_notes: Action
    calculate_rhythm: Action
    generate_sheet_music: Action
    calculate_fretting: Action
    generate_tab: Action


# an empty tab's message: near the top, its panel down to the bottom of the window
EMPTY_CLASSES = "w-full items-center pt-12 gap-2 text-muted min-h-[calc(100vh-13rem)]"


def action_button(label: str, icon: str, on_click: Action) -> ui.button:
    """The big button in the middle of an empty tab."""
    return ui.button(label, icon=icon, on_click=on_click).props("rounded unelevated no-caps").classes("mt-2")


def missing_inputs(track: Track) -> tuple[bool, bool]:
    """(no notes yet, no rhythm yet): what the quantized notes need."""
    folder = state.project_folder
    if folder is None:
        return True, True
    return not has_raw(folder, track.guid), load_rhythm(folder, track.guid) is None


def input_buttons(track: Track, actions: TrackActions | None) -> None:
    """Buttons for what the quantized notes still need: notes and / or rhythm."""
    if actions is None:
        return
    notes_missing, rhythm_missing = missing_inputs(track)
    with ui.row().classes("items-center gap-2"):
        if notes_missing:
            action_button("Calculate notes…", "piano", actions.calculate_notes)
        if rhythm_missing:
            action_button("Calculate rhythm…", "timer", actions.calculate_rhythm)
