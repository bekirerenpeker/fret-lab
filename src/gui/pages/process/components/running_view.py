from collections.abc import Callable

from nicegui import ui

from gui import jobs
from gui.jobs import CANCELLED, DONE, FAILED, Job


def _cancel(job: Job, button: ui.button) -> None:
    job.cancel_requested = True
    button.text = "Cancelling after this step…"
    button.disable()


async def _confirm_cancel(job: Job, button: ui.button) -> None:
    with ui.dialog() as dialog, ui.card():
        ui.label("Cancel processing? Nothing will be written.")
        with ui.row().classes("w-full justify-end"):
            ui.button("Keep processing", on_click=lambda: dialog.submit(False)).props("flat")
            ui.button("Cancel processing", color="negative", on_click=lambda: dialog.submit(True))
    confirmed = bool(await dialog)  # None (clicked outside) counts as keep processing
    if confirmed and job.state == jobs.RUNNING:  # it may have finished while the dialog was open
        _cancel(job, button)


def running_view(job: Job) -> None:
    """Shown while the track is being processed: current step, n of N, progress bar, Cancel."""
    with ui.card().props("bordered").classes("w-full max-w-2xl mx-auto mt-8 p-6 gap-3"):
        with ui.row().classes("items-center gap-3"):
            ui.spinner(size="md")
            ui.label("Processing").classes("text-xl font-bold")
        ui.label().classes("text-lg").bind_text_from(job, "step_name")
        ui.label().classes("text-sm text-grey-7").bind_text_from(job, "step_text")
        ui.linear_progress(show_value=False, size="12px").bind_value_from(job, "progress")
        with ui.row().classes("w-full justify-end"):
            cancel = ui.button("Cancel", icon="stop").props("flat color=negative")
            cancel.on_click(lambda: _confirm_cancel(job, cancel))
            if job.cancel_requested:
                _cancel(job, cancel)
        ui.label("You can leave this page: processing keeps going in the background.").classes(
            "text-xs text-grey-6"
        )


def result_view(job: Job, on_back: Callable[[], None]) -> None:
    """Shown once the job finished: what was created, or why it stopped."""

    def back() -> None:
        jobs.clear_job(job.track_id)
        on_back()

    def home() -> None:
        jobs.clear_job(job.track_id)
        ui.navigate.to("/")

    with ui.card().props("bordered").classes("w-full max-w-2xl mx-auto mt-8 p-6 gap-3"):
        if job.state == DONE:
            count = len(job.new_track_names)
            with ui.row().classes("items-center gap-3"):
                ui.icon("check_circle", color="positive", size="md")
                ui.label(f"Done: {count} track{'s' if count != 1 else ''} created").classes("text-xl font-bold")
            for name in job.new_track_names:
                ui.label(name)
        elif job.state == CANCELLED:
            with ui.row().classes("items-center gap-3"):
                ui.icon("cancel", color="grey", size="md")
                ui.label("Cancelled").classes("text-xl font-bold")
            ui.label("Nothing was written.")
        elif job.state == FAILED:
            with ui.row().classes("items-center gap-3"):
                ui.icon("error", color="negative", size="md")
                ui.label("Processing failed").classes("text-xl font-bold")
            ui.label(job.error or "").classes("text-negative whitespace-pre-wrap")
            ui.label("Nothing was written.")
        with ui.row().classes("w-full justify-end"):
            ui.button("Back to settings", on_click=back).props("flat")
            ui.button("Home", icon="home", on_click=home)
