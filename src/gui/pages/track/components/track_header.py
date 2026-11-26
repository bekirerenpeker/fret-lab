from collections.abc import Awaitable, Callable

from nicegui import ui

from core.models.track import Track
from gui import jobs, state
from gui.pages.track.components.rhythm_dialog import rhythm_dialog
from gui.shared.confirm_dialog import confirm_cancel


def _calculate_notes(track: Track) -> None:
    if state.project_folder is None:
        return
    try:
        jobs.start_notes(state.project_folder, track.guid, track.name)
    except RuntimeError as e:
        ui.notify(str(e), type="warning")


# the jobs the header shows (processing has its own page): kind -> what happens if one is cancelled
_HEADER_JOBS = {jobs.NOTES: "the current notes are kept", jobs.RHYTHM: "the current rhythm is kept"}


def _header_job(track: Track) -> jobs.Job | None:
    job = jobs.jobs.get(track.guid)
    return job if job is not None and job.kind in _HEADER_JOBS else None


async def _confirm_cancel(job: jobs.Job) -> None:
    if await confirm_cancel(
        f"Cancel {job.doing_text}? {_HEADER_JOBS[job.kind].capitalize()}.",
        "Keep calculating",
        "Cancel calculating",
    ):
        job.cancel_requested = True


@ui.refreshable
def _job_status(track: Track) -> None:
    """Progress bar + cancel while this track's notes or rhythm are being calculated."""
    job = _header_job(track)
    if job is None or job.state != jobs.RUNNING:
        return
    with ui.row().classes("items-center gap-2 no-wrap"):
        ui.label(f"{job.name}…").classes("text-sm text-grey-7")
        ui.linear_progress(show_value=False, size="8px").classes("w-40").bind_value_from(job, "step_fraction")
        ui.button(icon="close", on_click=lambda: _confirm_cancel(job)).props("flat round dense size=sm").tooltip(
            "Cancel"
        )


def _done_text(job: jobs.Job) -> str:
    if job.kind == jobs.NOTES:
        return "Notes calculated"
    return f'Rhythm copied from "{job.copied_from}"' if job.copied_from else "Rhythm calculated"


DoneFn = Callable[[], Awaitable[None]]


async def _report_finished(track: Track, on_done: dict[str, DoneFn | None]) -> None:
    """A notes / rhythm job of this track finished: say how it went, then forget it.

    on_done: per job kind, what to run after one succeeded.
    """
    job = _header_job(track)
    if job is None or job.state == jobs.RUNNING:
        return
    jobs.clear_job(track.guid)
    if job.state == jobs.DONE:
        ui.notify(_done_text(job), type="positive")
        callback = on_done.get(job.kind)
        if callback is not None:
            await callback()
    elif job.state == jobs.CANCELLED:
        ui.notify(f"{job.name} was cancelled: {_HEADER_JOBS[job.kind]}")
    else:
        ui.notify(f"{job.name} failed: {job.error}", type="negative", multi_line=True)


def track_header(
    track: Track, on_notes_calculated: DoneFn | None = None, on_rhythm_calculated: DoneFn | None = None
) -> None:
    """Back button, name, notes / rhythm job status, menu.

    on_notes_calculated / on_rhythm_calculated run after "Calculate notes" / "Calculate rhythm…" finished.
    """
    with ui.row().classes("w-full items-center"):
        ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")).props(
            "flat round dense"
        )
        ui.label(track.name).classes("text-2xl font-bold")
        _job_status(track)
        ui.space()  # pushes the menu to the far right
        with ui.button(icon="menu").props("flat"), ui.menu():
            ui.menu_item("Process audio…", on_click=lambda: ui.navigate.to(f"/track/{track.guid}/process"))
            ui.menu_item("Calculate notes", on_click=lambda: _calculate_notes(track))
            ui.menu_item("Calculate rhythm…", on_click=lambda: rhythm_dialog(track))

    seen_version = -1  # so a job that finished while the page was closed is reported on open
    client = ui.context.client

    async def watch_jobs() -> None:
        nonlocal seen_version
        # a page that was just left lives on for a few seconds: it must not report (and clear) the job
        if client.has_socket_connection and jobs.version != seen_version:
            seen_version = jobs.version
            _job_status.refresh()
            await _report_finished(track, {jobs.NOTES: on_notes_calculated, jobs.RHYTHM: on_rhythm_calculated})

    ui.timer(0.5, watch_jobs)
