from pathlib import Path

from nicegui import ui

from core.actions.project import create_new_project, is_project_valid, load_project_metadata
from core.actions.track import create_track_from_file
from gui import state
from gui.pages.home.components.track_list import track_list
from gui.pages.home.components.youtube_dialog import youtube_dialog
from gui.shared.dialogs import MEDIA_FILE_TYPES, pick_file, pick_folder
from gui.shared.guide import guide_button
from gui.shared.models_dialog import models_dialog
from gui.shared.run_action import run_action
from gui.shared.settings_dialog import settings_dialog


async def _open_project() -> None:
    folder = await pick_folder()
    if folder is None:
        return
    if not is_project_valid(folder):
        ui.notify("That folder isn't a FretLab project (no project.json): use New project to make one.", type="warning")
        return
    state.open_project(folder)
    ui.navigate.reload()  # redraw the whole page for the new project


async def _new_project() -> None:
    folder = await pick_folder()
    if folder is None:
        return
    path = Path(folder)
    try:
        # the picked folder is the project; its name is the project's name
        create_new_project(str(path.parent), path.name)
    except (ValueError, OSError) as e:
        ui.notify(str(e), type="negative")
        return
    state.open_project(folder)
    ui.navigate.reload()


async def _create_track_from_media() -> None:
    if state.project_folder is None:
        return
    file = await pick_file(MEDIA_FILE_TYPES)
    if file is None:
        return
    await run_action(
        f"Importing {Path(file).name}…",
        create_track_from_file,
        state.project_folder,
        file,
        Path(file).stem,
        on_done=track_list.refresh,
    )


@ui.refreshable
def project_header() -> None:
    """The project's name (FretLab without one) and the main menu."""
    has_project = state.project_folder is not None
    title = load_project_metadata(state.project_folder).name if has_project else "FretLab"
    with ui.row().classes("w-full items-center"):
        ui.label(title).classes("text-2xl font-bold")
        ui.space()  # pushes the menu to the right
        guide_button("home")
        with ui.button(icon="menu").props("flat"), ui.menu():
            ui.menu_item("Open project", on_click=_open_project)
            ui.menu_item("New project", on_click=_new_project)
            if has_project:
                ui.menu_item("Create track from media", on_click=_create_track_from_media)
                ui.menu_item("Create track from YouTube…", on_click=lambda: youtube_dialog(track_list.refresh))
            ui.separator()
            ui.menu_item("Models…", on_click=lambda: models_dialog())
            ui.menu_item("Settings…", on_click=lambda: settings_dialog())
