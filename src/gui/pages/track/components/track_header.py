from collections.abc import Awaitable, Callable

from nicegui import ui

from core.actions.fretting import fretting_file
from core.actions.parts import enabled_parts
from core.models.track import Track
from gui import jobs, state
from gui.pages.track.components.fretting_dialog import fretting_dialog
from gui.pages.track.components.notes_dialog import notes_dialog
from gui.pages.track.components.rhythm_dialog import rhythm_dialog
from gui.pages.track.components.sheet_music_dialog import sheet_music_dialog
from gui.pages.track.components.tab_dialog import tab_dialog
from gui.pages.track.components.track_actions import inputs_ready
from gui.shared.confirm_dialog import confirm_cancel
from gui.shared.guide import guide_button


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
        jobs.cancel(job)


def _open_processing(track: Track) -> None:
    # the page takes a moment to build: a spinner meanwhile (gone with this page)
    ui.notification("Opening the processing page…", spinner=True, timeout=None)
    ui.navigate.to(f"/track/{track.guid}/process")


@ui.refreshable
def _job_status(track: Track) -> None:
    """Progress bar + cancel while this track's notes or rhythm are being calculated; a spinner while its sheet
    music / fretting / tab is (both can run at once)."""
    light = jobs.light_running(track.guid)
    if light is not None:  # sheet music / fretting / tab: no progress to show, no cancel
        with ui.row().classes("items-center gap-2 no-wrap"):
            ui.spinner(size="sm")
            ui.label(light.status_text).classes("text-sm text-muted")
    job = _header_job(track)
    if job is None or job.state != jobs.RUNNING:
        return
    with ui.row().classes("items-center gap-2 no-wrap"):
        ui.label().classes("text-sm text-muted").bind_text_from(job, "status_text")
        ui.linear_progress(show_value=False, size="8px").classes("w-40").bind_value_from(job, "step_fraction")
        ui.button(icon="close", on_click=lambda: _confirm_cancel(job)).props("flat round dense size=sm").tooltip(
            "Cancel"
        ).bind_visibility_from(job, "cancel_requested", backward=lambda c: not c)
        ui.spinner(size="sm").bind_visibility_from(job, "cancel_requested")  # cancelling: until it stops


_LIGHT_DONE = {
    jobs.SHEET_MUSIC: ("Sheet music generated", "generate the sheet music"),
    jobs.FRETTING: ("Fretting calculated", "calculate the fretting"),
    jobs.TAB: ("Tab generated", "generate the tab"),
}


async def _report_light(track: Track, on_done: "dict[str, DoneFn]") -> None:
    """The track's sheet music / fretting / tab job finished: say how it went, then forget it."""
    job = jobs.light_jobs.get(track.guid)
    if job is None or job.state == jobs.RUNNING:
        return
    jobs.clear_light_job(track.guid)
    done_text, what = _LIGHT_DONE[job.kind]
    if job.state == jobs.FAILED:
        ui.notify(f"Could not {what}: {job.error}", type="negative", multi_line=True)
        return
    if job.warning:
        ui.notify(f"Could not {what} for every part:\n{job.warning}", type="warning", multi_line=True)
    else:
        ui.notify(done_text, type="positive")
    await on_done[job.kind]()


def _done_text(job: jobs.Job) -> str:
    if job.kind == jobs.NOTES:
        return f"Notes calculated with {job.model_name}"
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


async def _nothing() -> None:
    pass


def track_header(
    track: Track,
    on_notes_calculated: DoneFn | None = None,
    on_rhythm_calculated: DoneFn | None = None,
    on_sheet_music_generated: DoneFn = _nothing,
    on_fretting_calculated: DoneFn = _nothing,
    on_tab_generated: DoneFn = _nothing,
    open_tab: Callable[[], str] = lambda: "Audio",
) -> None:
    """Back button, name, notes / rhythm job status, menu.

    on_notes_calculated / on_rhythm_calculated run after "Calculate notes…" / "Calculate rhythm…" finished,
    on_sheet_music_generated after "Generate sheet music…", on_fretting_calculated after "Calculate fretting…",
    on_tab_generated after "Generate tab…".
    """
    with ui.row().classes("w-full items-center"):
        ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")).props(
            "flat round dense"
        )
        ui.label(track.name).classes("text-2xl font-bold")
        _job_status(track)
        ui.space()  # pushes the menu to the far right
        guide_button(open_tab)  # the guide of the tab open now
        with ui.button(icon="menu").props("flat"), ui.menu() as menu:
            ui.menu_item("Process audio…", on_click=lambda: _open_processing(track))
            ui.menu_item("Calculate notes…", on_click=lambda: notes_dialog(track))
            ui.menu_item("Calculate rhythm…", on_click=lambda: rhythm_dialog(track))
            with ui.menu_item(on_click=lambda: sheet_music_dialog(track)) as sheet_item:
                with ui.item_section():
                    ui.item_label("Generate sheet music…")
                    # a disabled item can't show a tooltip: the reason is written under it
                    sheet_reason = ui.item_label("Needs quantized notes: open the Quantized tab first").props(
                        "caption"
                    )
            with ui.menu_item(on_click=lambda: fretting_dialog(track)) as fretting_item:
                with ui.item_section():
                    ui.item_label("Calculate fretting…")
                    fretting_reason = ui.item_label("Needs quantized notes: open the Quantized tab first").props(
                        "caption"
                    )
            with ui.menu_item(on_click=lambda: tab_dialog(track)) as tab_item:
                with ui.item_section():
                    ui.item_label("Generate tab…")
                    tab_reason = ui.item_label("Needs a fretting: use Calculate fretting… first").props("caption")

    def update_menu() -> None:
        """The menu opens: sheet music / fretting only once the track has quantized notes (in a part that is on),
        the tab once a part that is on has a fretting (they may be new)."""
        folder = state.project_folder
        parts = enabled_parts(folder, track.guid) if folder is not None else []
        quantized = bool(parts) and inputs_ready(track)  # the saved quantized notes may be from older notes
        fretted = quantized and folder is not None and any(fretting_file(folder, track.guid, p.id).is_file() for p in parts)
        for item, reason, ready in (
            (sheet_item, sheet_reason, quantized),
            (fretting_item, fretting_reason, quantized),
            (tab_item, tab_reason, fretted),
        ):
            item.set_enabled(ready)
            reason.set_visibility(not ready)

    update_menu()
    menu.on_value_change(lambda e: update_menu() if e.value else None)

    seen_version = -1  # so a job that finished while the page was closed is reported on open
    client = ui.context.client

    async def watch_jobs() -> None:
        nonlocal seen_version
        # a page that was just left lives on for a few seconds: it must not report (and clear) the job
        if client.has_socket_connection and jobs.version != seen_version:
            seen_version = jobs.version
            _job_status.refresh()
            await _report_finished(track, {jobs.NOTES: on_notes_calculated, jobs.RHYTHM: on_rhythm_calculated})
            await _report_light(
                track,
                {
                    jobs.SHEET_MUSIC: on_sheet_music_generated,
                    jobs.FRETTING: on_fretting_calculated,
                    jobs.TAB: on_tab_generated,
                },
            )

    ui.timer(0.5, watch_jobs)
