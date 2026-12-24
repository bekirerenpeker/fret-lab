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
    go_to: Callable[[str], None]  # switch to a tab (by its name)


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


def inputs_ready(track: Track) -> bool:
    """The track has notes and a rhythm: the quantized notes (and everything after them) can be made."""
    return not any(missing_inputs(track))


def go_button(actions: TrackActions | None, tab: str) -> None:
    """An empty tab that can't be filled yet: a button to the tab it needs first (which, if it isn't ready
    either, offers the one before it)."""
    if actions is not None:
        action_button(f"Go to the {tab} tab", "arrow_forward", lambda: actions.go_to(tab)).props("outline")
