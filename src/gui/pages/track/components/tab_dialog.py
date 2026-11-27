from collections.abc import Awaitable, Callable

from nicegui import run, ui

from core.actions.tab import generate_tab, has_tab, load_tab_settings
from core.models.track import Track
from core.serialize import class_from_dict, dict_from_class
from core.tab.settings import TabSettings
from gui import state
from gui.pages.process.components.settings_form import settings_form


async def tab_dialog(track: Track, on_generated: Callable[[], Awaitable[None]]) -> None:
    """ "Generate tab…": the settings (starting from the ones last used; the first time from the sheet
    music's), Generate.

    Writes the tab from the fretting in the background; on_generated runs afterwards.
    """
    project_folder = state.project_folder
    if project_folder is None:
        return
    values = dict_from_class(load_tab_settings(project_folder, track.guid))
    replaces = has_tab(project_folder, track.guid)

    with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full"):
        ui.label("Generate tab").classes("text-lg font-bold")
        ui.label(
            "Writes the fretting as a tab (with the notes on a staff above it), shown in the Tab tab. Notes the "
            "fretting left out are not in it."
            + (" Replaces the current tab." if replaces else "")
        ).classes("text-sm text-grey-8")
        with ui.column().classes("w-full") as form:
            settings_form(TabSettings, values, values.update, on_reset=values.clear)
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
        if on:  # the settings can't change while it runs; no closing by clicking outside / Esc
            form.classes("pointer-events-none opacity-50")
            dialog.props("persistent")
        else:
            form.classes(remove="pointer-events-none opacity-50")
            dialog.props(remove="persistent")

    async def generate() -> None:
        error.set_visibility(False)
        set_running(True)
        try:
            settings = class_from_dict(TabSettings, values)
            await run.io_bound(generate_tab, project_folder, track.guid, settings)
        except Exception as e:  # no fretting / quantized notes any more, music21, ...
            set_running(False)
            error.set_text(f"Could not generate the tab: {e or type(e).__name__}")
            error.set_visibility(True)
            return
        set_running(False)
        dialog.close()
        ui.notify("Tab generated", type="positive")
        await on_generated()

    generate_button.on_click(generate)
    await dialog
    dialog.delete()
