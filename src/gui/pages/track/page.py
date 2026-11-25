from nicegui import ui

from core.actions.track import load_track_metadata, track_exists
from core.models.track import Track
from gui import state
from gui.pages.track.components.audio_tab.audio_tab import audio_tab
from gui.pages.track.components.track_header import track_header


def track_tabs(track: Track) -> None:
    with ui.tabs().classes("w-full") as tabs:
        audio_tab_handle = ui.tab("Audio").classes("w-full")
        notes_tab_handle = ui.tab("Notes").classes("w-full")
    with ui.tab_panels(tabs, value=audio_tab_handle).classes("w-full"):
        with ui.tab_panel(audio_tab_handle):
            audio_tab(track)
        with ui.tab_panel(notes_tab_handle):
            ui.label("Second tab")


@ui.page("/track/{track_id}")
def track_details(track_id: str) -> None:
    if state.project_folder is None or not track_exists(state.project_folder, track_id):
        ui.navigate.to("/")
        return

    track = load_track_metadata(state.project_folder, track_id)
    track_header(track)
    ui.separator()
    track_tabs(track)
