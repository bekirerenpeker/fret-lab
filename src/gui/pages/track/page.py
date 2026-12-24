from nicegui import run, ui

from core.actions.quantize import refresh_quantized
from core.actions.track import load_track_metadata, track_exists
from core.models.track import Track
from gui import state, theme
from gui.pages.track.components.audio_tab.audio_tab import audio_tab
from gui.pages.track.components.fretting_tab.fretting_tab import FrettingTab
from gui.pages.track.components.notes_tab.notes_tab import NotesTab
from gui.pages.track.components.quantized_tab.quantized_tab import QuantizedTab
from gui.pages.track.components.rhythm_tab.rhythm_tab import RhythmTab
from gui.pages.track.components.sheet_music_tab.sheet_music_tab import SheetMusicTab
from gui.pages.track.components.tab_sheet_tab.tab_sheet_tab import TabSheetTab
from gui.pages.track.components.track_header import track_header
from gui.pages.track.components.fretting_dialog import fretting_dialog
from gui.pages.track.components.notes_dialog import notes_dialog
from gui.pages.track.components.rhythm_dialog import rhythm_dialog
from gui.pages.track.components.sheet_music_dialog import sheet_music_dialog
from gui.pages.track.components.tab_dialog import tab_dialog
from gui.pages.track.components.track_actions import TrackActions
from gui.shared.busy import busy_label


async def _refresh_quantized(track: Track) -> None:
    """The notes / quantized notes brought up to date (in the background) before a later step's tab checks
    what is out of date against them."""
    if state.project_folder is None:
        return
    try:
        await run.io_bound(refresh_quantized, state.project_folder, track.guid)
    except Exception as e:
        ui.notify(f"Could not bring the quantized notes up to date: {e}", type="negative", multi_line=True)


def _tab_name(value) -> str:
    """The open tab's name (the tabs' value is its name, or the tab itself before any was clicked)."""
    if isinstance(value, ui.tab):
        return value._props.get("name", "Audio")
    return value or "Audio"


def track_tabs(
    track: Track,
    actions: TrackActions,
) -> tuple[ui.tabs, NotesTab, RhythmTab, QuantizedTab, SheetMusicTab, FrettingTab, TabSheetTab]:
    async def tab_changed(e) -> None:
        if e.value in ("Sheet Music", "Fretting", "Tab"):
            busy.set_visibility(True)  # it may take a moment: the tab would look stuck
            try:
                await _refresh_quantized(track)
            finally:
                busy.set_visibility(False)
        if e.value == "Notes":
            await notes_tab.show()  # built on first open; brings the notes up to date every time
        elif e.value == "Rhythm":
            rhythm_tab.show()  # built on first open; shows the saved rhythm every time
        elif e.value == "Quantized":
            await quantized_tab.show()  # built on first open; quantizes again every time
        elif e.value == "Sheet Music":
            sheet_music_tab.show()  # built on first open; reloads the score if it was generated again
        elif e.value == "Fretting":
            fretting_tab.show()  # built on first open; reloads the fretting if it was calculated again
        elif e.value == "Tab":
            tab_sheet_tab.show()  # built on first open; reloads the tab if it was generated again

    with ui.element("div").classes("w-full relative"):
        with ui.tabs(on_change=tab_changed).classes("w-full") as tabs:
            audio_tab_handle = ui.tab("Audio").classes("w-full")
            notes_tab_handle = ui.tab("Notes").classes("w-full")
            rhythm_tab_handle = ui.tab("Rhythm").classes("w-full")
            quantized_tab_handle = ui.tab("Quantized").classes("w-full")
            sheet_music_tab_handle = ui.tab("Sheet Music").classes("w-full")
            fretting_tab_handle = ui.tab("Fretting").classes("w-full")
            tab_sheet_tab_handle = ui.tab("Tab").classes("w-full")
        # just under the tab bar, over the tab's content: no layout jump
        busy = busy_label("Bringing the notes up to date…").classes("absolute right-2 -bottom-7 z-10")
        busy.set_visibility(False)
    with ui.tab_panels(tabs, value=audio_tab_handle).classes("w-full"):
        with ui.tab_panel(audio_tab_handle):
            audio_tab(track)
        with ui.tab_panel(notes_tab_handle):
            notes_tab = NotesTab(track, actions)
        with ui.tab_panel(rhythm_tab_handle):
            rhythm_tab = RhythmTab(track, actions)
        with ui.tab_panel(quantized_tab_handle):
            quantized_tab = QuantizedTab(track, actions)
        with ui.tab_panel(sheet_music_tab_handle):
            sheet_music_tab = SheetMusicTab(track, actions)
        with ui.tab_panel(fretting_tab_handle):
            fretting_tab = FrettingTab(track, actions)
        with ui.tab_panel(tab_sheet_tab_handle):
            tab_sheet_tab = TabSheetTab(track, actions)
    return tabs, notes_tab, rhythm_tab, quantized_tab, sheet_music_tab, fretting_tab, tab_sheet_tab


@ui.page("/track/{track_id}")
def track_details(track_id: str) -> None:
    theme.setup()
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

    async def sheet_music_generated() -> None:
        if sheet_music_tab.built:  # not opened yet: it loads the score when it is
            sheet_music_tab.show()

    async def fretting_calculated() -> None:
        if fretting_tab.built:  # not opened yet: it loads the fretting when it is
            fretting_tab.show()
        if tab_sheet_tab.built:  # its out-of-date notice
            tab_sheet_tab.show()

    async def tab_generated() -> None:
        if tab_sheet_tab.built:  # not opened yet: it loads the tab when it is
            tab_sheet_tab.show()

    track_header(
        track,
        on_notes_calculated=notes_calculated,
        on_rhythm_calculated=rhythm_calculated,
        on_sheet_music_generated=sheet_music_generated,
        on_fretting_calculated=fretting_calculated,
        on_tab_generated=tab_generated,
        open_tab=lambda: _tab_name(tabs.value),
    )
    ui.separator()
    # the empty tabs' buttons: the same dialogs as the track menu
    actions = TrackActions(
        calculate_notes=lambda: notes_dialog(track),
        calculate_rhythm=lambda: rhythm_dialog(track),
        generate_sheet_music=lambda: sheet_music_dialog(track),
        calculate_fretting=lambda: fretting_dialog(track),
        generate_tab=lambda: tab_dialog(track),
        go_to=lambda name: tabs.set_value(name),  # the tabs are made just below
    )
    tabs, notes_tab, rhythm_tab, quantized_tab, sheet_music_tab, fretting_tab, tab_sheet_tab = track_tabs(track, actions)
