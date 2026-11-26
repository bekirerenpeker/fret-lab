from nicegui import ui

from core.actions.project import is_project_valid
from gui import jobs, state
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

    # a job started / finished: rebuild the list (new tracks appear, badges change)
    seen_version = jobs.version

    def watch_jobs() -> None:
        nonlocal seen_version
        if jobs.version != seen_version:
            seen_version = jobs.version
            track_list.refresh()

    ui.timer(0.5, watch_jobs)
