from collections.abc import Awaitable, Callable

from nicegui import ui

from core.models.track import Track
from gui import jobs, state
from gui.shared.confirm_dialog import confirm_cancel


def _calculate_notes(track: Track) -> None:
    if state.project_folder is None:
        return
    try:
        jobs.start_notes(state.project_folder, track.guid, track.name)
    except RuntimeError as e:
        ui.notify(str(e), type="warning")


async def _confirm_cancel(job: jobs.Job) -> None:
    if await confirm_cancel(
        "Cancel calculating notes? The current notes are kept.", "Keep calculating", "Cancel calculating"
    ):
        job.cancel_requested = True


@ui.refreshable
def _notes_status(track: Track) -> None:
    """Progress bar + cancel while this track's notes are being calculated."""
    job = jobs.job_of_kind(track.guid, jobs.NOTES)
    if job is None or job.state != jobs.RUNNING:
        return
    with ui.row().classes("items-center gap-2 no-wrap"):
        ui.label("Calculating notes…").classes("text-sm text-grey-7")
        ui.linear_progress(show_value=False, size="8px").classes("w-40").bind_value_from(job, "step_fraction")
        ui.button(icon="close", on_click=lambda: _confirm_cancel(job)).props("flat round dense size=sm").tooltip(
            "Cancel"
        )


async def _report_finished(track: Track, on_done: Callable[[], Awaitable[None]] | None) -> None:
    """A notes job of this track finished: say how it went, then forget it."""
    job = jobs.job_of_kind(track.guid, jobs.NOTES)
    if job is None or job.state == jobs.RUNNING:
        return
    jobs.clear_job(track.guid)
    if job.state == jobs.DONE:
        ui.notify("Notes calculated", type="positive")
        if on_done is not None:
            await on_done()
    elif job.state == jobs.CANCELLED:
        ui.notify("Calculating notes was cancelled: the current notes are kept")
    else:
        ui.notify(f"Calculating notes failed: {job.error}", type="negative", multi_line=True)


def track_header(track: Track, on_notes_calculated: Callable[[], Awaitable[None]] | None = None) -> None:
    """Back button, name, notes job status, menu. on_notes_calculated runs after "Calculate notes" finished."""
    with ui.row().classes("w-full items-center"):
        ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")).props(
            "flat round dense"
        )
        ui.label(track.name).classes("text-2xl font-bold")
        _notes_status(track)
        ui.space()  # pushes the menu to the far right
        with ui.button(icon="menu").props("flat"), ui.menu():
            ui.menu_item("Process audio…", on_click=lambda: ui.navigate.to(f"/track/{track.guid}/process"))
            ui.menu_item("Calculate notes", on_click=lambda: _calculate_notes(track))

    seen_version = -1  # so a job that finished while the page was closed is reported on open
    client = ui.context.client

    async def watch_jobs() -> None:
        nonlocal seen_version
        # a page that was just left lives on for a few seconds: it must not report (and clear) the job
        if client.has_socket_connection and jobs.version != seen_version:
            seen_version = jobs.version
            _notes_status.refresh()
            await _report_finished(track, on_notes_calculated)

    ui.timer(0.5, watch_jobs)
