from nicegui import ui

from core.actions.rhythm import load_rhythm, tracks_with_same_timing
from core.models.track import Track
from core.rhythm.settings import RhythmSettings
from gui import jobs, state
from gui.pages.process.components.settings_form import settings_form


async def rhythm_dialog(track: Track) -> None:
    """ "Calculate rhythm…": the settings, Calculate, or Copy from another track (same length only).

    The settings start as the ones the current rhythm was calculated with (defaults if there is none).
    """
    project_folder = state.project_folder
    if project_folder is None:
        return
    current = load_rhythm(project_folder, track.guid)
    values = dict(current.settings) if current else {}
    same_timing = tracks_with_same_timing(project_folder, track.guid)

    with ui.dialog() as dialog, ui.card().classes("w-[30rem] max-w-full"):
        ui.label("Calculate rhythm").classes("text-lg font-bold")
        ui.label(
            "Finds the beats and bars of this track."
            + (" Replaces its current rhythm." if current else "")
        ).classes("text-sm text-grey-8")
        settings_form(RhythmSettings, values, values.update, on_reset=values.clear)

        with ui.row().classes("w-full items-center no-wrap gap-2 mt-2"):
            with ui.button("Copy from another track…", icon="content_copy").props("flat no-caps") as copy_button:
                with ui.menu():
                    for other in same_timing:
                        has_rhythm = load_rhythm(project_folder, other.guid) is not None
                        with ui.menu_item(on_click=lambda other=other: dialog.submit(other)):
                            with ui.item_section():
                                ui.item_label(other.name)
                                ui.item_label(
                                    "Has a rhythm: copied as it is"
                                    if has_rhythm
                                    else "No rhythm yet: calculated there with these settings, saved on both"
                                ).props("caption")
            copy_button.set_enabled(bool(same_timing))
            ui.space()
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Calculate", on_click=lambda: dialog.submit(track))
        if not same_timing:
            ui.label("No other track has the same length, so there is nothing to copy from.").classes(
                "text-xs text-grey-7"
            )

    chosen: Track | None = await dialog
    if chosen is None:
        return
    copy_from = None if chosen.guid == track.guid else (chosen.guid, chosen.name)
    try:
        jobs.start_rhythm(project_folder, track.guid, track.name, values, copy_from)
    except RuntimeError as e:
        ui.notify(str(e), type="warning")
