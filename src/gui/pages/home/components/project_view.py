from nicegui import ui

from core.actions.project import is_project_valid
from gui import state
from gui.pages.home.components.project_header import project_header
from gui.pages.home.components.track_list import track_list


@ui.refreshable
def project_view() -> None:
    if state.project_folder is None:
        ui.label("No project open")
        return
    if not is_project_valid(state.project_folder):
        ui.label(f"Not a valid project: {state.project_folder}").classes(
            "text-negative"
        )
        return

    project_header()
    ui.separator()
    track_list()
