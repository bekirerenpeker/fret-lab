from nicegui import ui

from core.actions.track import delete_track, get_tracks_in_project, save_track_metadata
from core.models.track import Track
from gui import jobs, state
from gui.shared.confirm_dialog import confirm_delete


async def _rename(track: Track) -> None:
    with ui.dialog() as dialog, ui.card():
        name = ui.input("Name", value=track.name).classes("w-64")
        name.on("keydown.enter", lambda: dialog.submit(name.value))
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
            ui.button("Apply", on_click=lambda: dialog.submit(name.value))
    new_name = await dialog  # None if cancelled or clicked outside
    if new_name and new_name.strip() and state.project_folder:
        track.name = new_name.strip()
        save_track_metadata(state.project_folder, track)
        track_list.refresh()


async def _delete(track: Track) -> None:
    if jobs.is_running(track.guid):
        doing = jobs.jobs[track.guid].doing_text
        ui.notify(f"This track is {doing}: it can't be deleted now", type="warning")
        return
    if await confirm_delete(track.name) and state.project_folder:
        delete_track(state.project_folder, track.guid)
        track_list.refresh()


def _open(track: Track, button: ui.button) -> None:
    job = jobs.job_of_kind(track.guid, jobs.PROCESSING)
    if job and job.state == jobs.RUNNING:  # being processed: go to its running view
        ui.navigate.to(f"/track/{track.guid}/process")
        return
    # the track page takes a moment to build (waveform peaks): show a spinner meanwhile
    button.props("loading")
    ui.navigate.to(f"/track/{track.guid}")


def _job_status(track: Track) -> None:
    """Spinner + "Processing n/N" / "Calculating notes…" while a job runs, a red badge if it failed."""
    job = jobs.jobs.get(track.guid)
    if job is None:
        return
    if job.state == jobs.RUNNING and job.kind == jobs.NOTES:
        ui.spinner(size="sm")
        ui.label("Calculating notes…").classes("text-sm text-grey-7")
    elif job.state == jobs.RUNNING:
        ui.spinner(size="sm")
        ui.label().classes("text-sm text-grey-7").bind_text_from(
            job, "step_index", backward=lambda _: f"Processing {job.step_index}/{job.step_count}"
        )
    elif job.state == jobs.FAILED:
        failed = "Processing failed" if job.kind == jobs.PROCESSING else "Calculating notes failed"
        with ui.badge(failed, color="negative"):
            ui.tooltip(job.error or "")


@ui.refreshable
def track_card(track: Track) -> None:
    with (
        ui.card().props("bordered").classes("p-4 w-full"),
        ui.row().classes("w-full items-center"),
    ):
        ui.label(track.name).classes("text-lg font-bold")
        _job_status(track)
        ui.space()
        ui.button(icon="edit", on_click=lambda: _rename(track)).props(
            "flat round dense"
        )
        delete_button = ui.button(icon="delete", on_click=lambda: _delete(track)).props(
            "flat round dense"
        )
        if jobs.is_running(track.guid):
            delete_button.disable()
        open_button = ui.button(icon="arrow_forward").props("flat round dense")
        open_button.on_click(lambda: _open(track, open_button))


@ui.refreshable
def track_list() -> None:
    if state.project_folder is None:
        ui.label("No project open")
        return
    with ui.row().classes("gap-4 w-full"):
        for track in get_tracks_in_project(state.project_folder):
            track_card(track)
