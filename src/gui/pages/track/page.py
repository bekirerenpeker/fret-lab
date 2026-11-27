from nicegui import ui

from core.actions.track import load_track_metadata, track_exists
from core.models.track import Track
from gui import state
from gui.pages.track.components.audio_tab.audio_tab import audio_tab
from gui.pages.track.components.notes_tab.notes_tab import NotesTab
from gui.pages.track.components.quantized_tab.quantized_tab import QuantizedTab
from gui.pages.track.components.rhythm_tab.rhythm_tab import RhythmTab
from gui.pages.track.components.track_header import track_header


def track_tabs(track: Track) -> tuple[NotesTab, RhythmTab, QuantizedTab]:
    async def tab_changed(e) -> None:
        if e.value == "Notes":
            await notes_tab.show()  # built on first open; brings the notes up to date every time
        elif e.value == "Rhythm":
            rhythm_tab.show()  # built on first open; shows the saved rhythm every time
        elif e.value == "Quantized":
            await quantized_tab.show()  # built on first open; quantizes again every time

    with ui.tabs(on_change=tab_changed).classes("w-full") as tabs:
        audio_tab_handle = ui.tab("Audio").classes("w-full")
        notes_tab_handle = ui.tab("Notes").classes("w-full")
        rhythm_tab_handle = ui.tab("Rhythm").classes("w-full")
        quantized_tab_handle = ui.tab("Quantized").classes("w-full")
    with ui.tab_panels(tabs, value=audio_tab_handle).classes("w-full"):
        with ui.tab_panel(audio_tab_handle):
            audio_tab(track)
        with ui.tab_panel(notes_tab_handle):
            notes_tab = NotesTab(track)
        with ui.tab_panel(rhythm_tab_handle):
            rhythm_tab = RhythmTab(track)
        with ui.tab_panel(quantized_tab_handle):
            quantized_tab = QuantizedTab(track)
    return notes_tab, rhythm_tab, quantized_tab


@ui.page("/track/{track_id}")
def track_details(track_id: str) -> None:
    if state.project_folder is None or not track_exists(state.project_folder, track_id):
        ui.navigate.to("/")
        return

    track = load_track_metadata(state.project_folder, track_id)

    async def notes_calculated() -> None:
        if notes_tab.built:  # not opened yet: it calculates when it is
            await notes_tab.show()
        if quantized_tab.built:
            await quantized_tab.show()

    async def rhythm_calculated() -> None:
        if rhythm_tab.built:  # not opened yet: it loads when it is
            rhythm_tab.show()
        if quantized_tab.built:
            await quantized_tab.show()

    track_header(track, on_notes_calculated=notes_calculated, on_rhythm_calculated=rhythm_calculated)
    ui.separator()
    notes_tab, rhythm_tab, quantized_tab = track_tabs(track)
