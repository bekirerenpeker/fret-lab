from nicegui import ui

from core.actions.project import is_project_valid
from gui import jobs, state
from gui.pages.home.components.project_header import project_header
from gui.pages.home.components.track_list import track_list


@ui.refreshable
def project_view() -> None:
    if state.project_folder is not None and not is_project_valid(state.project_folder):
        state.close_project()  # its folder is gone / broken since it was opened: forget it
    project_header()
    if state.project_folder is None:
        with ui.column().classes("w-full items-center mt-16 gap-2 text-muted"):
            ui.icon("folder_open", size="xl")
            ui.label("No project open").classes("text-lg")
            ui.label(
                "Open a project or make a new one in the menu (top right). A project is a folder that holds its "
                "tracks."
            ).classes("text-sm")
        return
    ui.separator()
    track_list()

    # a job started / finished: rebuild the list (new tracks appear, badges change)
    seen_version = jobs.version

    def watch_jobs() -> None:
        nonlocal seen_version
        if jobs.version != seen_version:
            seen_version = jobs.version
            track_list.refresh()

    ui.timer(0.5, watch_jobs)
