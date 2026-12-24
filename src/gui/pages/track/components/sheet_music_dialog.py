from nicegui import ui

from core.actions.sheet_music import generate_sheet_music, has_sheet_music, load_sheet_music_settings
from core.models.track import Track
from core.serialize import class_from_dict, dict_from_class
from core.sheet_music.settings import SheetMusicSettings
from gui import jobs, state
from gui.pages.process.components.settings_form import settings_form
from gui.pages.track.components.part_picker import current_part, parts_note, start_background


async def sheet_music_dialog(track: Track) -> None:
    """ "Generate sheet music…": the settings (starting from the ones last used), Generate.

    Generate closes it and writes the score of every part that is on (the same settings for each) from its
    quantized notes as a background job (its progress in the track header). Starts from the settings of the
    part shown in the tabs.
    """
    project_folder = state.project_folder
    if project_folder is None:
        return
    shown, parts = current_part(project_folder, track.guid)
    values = dict_from_class(load_sheet_music_settings(project_folder, track.guid, shown.id if shown else "all"))
    replaces = any(has_sheet_music(project_folder, track.guid, p.id) for p in parts)

    with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full"):
        ui.label("Generate sheet music").classes("text-lg font-bold")
        ui.label(
            "Writes the quantized notes as a score (standard notation), shown in the Sheet Music tab."
            + parts_note(parts)
            + (" Replaces the current score." if replaces else "")
        ).classes("text-sm text-soft")
        with ui.column().classes("w-full") as form:
            settings_form(SheetMusicSettings, values, values.update, on_reset=values.clear)
        error = ui.label().classes("text-sm text-negative whitespace-pre-line")
        error.set_visibility(False)
        with ui.row().classes("w-full items-center no-wrap gap-2 mt-2"):
            ui.space()
            ui.button("Cancel", on_click=dialog.close).props("flat")
            generate_button = ui.button("Generate")

    def generate() -> None:
        settings = class_from_dict(SheetMusicSettings, values)
        if start_background(
            track,
            jobs.SHEET_MUSIC,
            lambda part_id: generate_sheet_music(project_folder, track.guid, settings, part_id),
            error,
        ):
            dialog.close()

    generate_button.on_click(generate)
    await dialog
    dialog.delete()
