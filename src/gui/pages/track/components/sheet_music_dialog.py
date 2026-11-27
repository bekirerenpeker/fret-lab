from collections.abc import Awaitable, Callable

from nicegui import run, ui

from core.actions.sheet_music import generate_sheet_music, has_sheet_music, load_sheet_music_settings
from core.models.track import Track
from core.serialize import class_from_dict, dict_from_class
from core.sheet_music.settings import SheetMusicSettings
from gui import state
from gui.pages.process.components.settings_form import settings_form


async def sheet_music_dialog(track: Track, on_generated: Callable[[], Awaitable[None]]) -> None:
    """ "Generate sheet music…": the settings (starting from the ones last used), Generate.

    Writes the score from the quantized notes in the background; on_generated runs afterwards.
    """
    project_folder = state.project_folder
    if project_folder is None:
        return
    values = dict_from_class(load_sheet_music_settings(project_folder, track.guid))
    replaces = has_sheet_music(project_folder, track.guid)

    with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full"):
        ui.label("Generate sheet music").classes("text-lg font-bold")
        ui.label(
            "Writes the quantized notes as a score (standard notation), shown in the Sheet Music tab."
            + (" Replaces the current score." if replaces else "")
        ).classes("text-sm text-grey-8")
        with ui.column().classes("w-full") as form:
            settings_form(SheetMusicSettings, values, values.update, on_reset=values.clear)
        error = ui.label().classes("text-sm text-negative whitespace-pre-line")
        error.set_visibility(False)
        with ui.row().classes("w-full items-center no-wrap gap-2 mt-2"):
            with ui.row().classes("items-center gap-2") as running:
                ui.spinner(size="sm")
                ui.label("Generating…").classes("text-sm text-grey-8")
            running.set_visibility(False)
            ui.space()
            cancel_button = ui.button("Cancel", on_click=dialog.close).props("flat")
            generate_button = ui.button("Generate")

    def set_running(on: bool) -> None:
        running.set_visibility(on)
        for button in (cancel_button, generate_button):
            button.set_enabled(not on)
        if on:  # the settings can't change while it runs
            form.classes("pointer-events-none opacity-50")
        else:
            form.classes(remove="pointer-events-none opacity-50")
        if on:  # no closing by clicking outside / Esc while it runs
            dialog.props("persistent")
        else:
            dialog.props(remove="persistent")

    async def generate() -> None:
        error.set_visibility(False)
        set_running(True)
        try:
            settings = class_from_dict(SheetMusicSettings, values)
            await run.io_bound(generate_sheet_music, project_folder, track.guid, settings)
        except Exception as e:  # no quantized notes any more, music21, ...
            set_running(False)
            error.set_text(f"Could not generate the sheet music: {e or type(e).__name__}")
            error.set_visibility(True)
            return
        set_running(False)
        dialog.close()
        ui.notify("Sheet music generated", type="positive")
        await on_generated()

    generate_button.on_click(generate)
    await dialog
    dialog.delete()
