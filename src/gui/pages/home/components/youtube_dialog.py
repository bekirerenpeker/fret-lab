from collections.abc import Callable

from nicegui import run, ui

from core.actions.track import create_track_from_youtube
from core.youtube import YoutubeCancelled
from gui import state


def parse_time(text: str) -> float | None:
    """ "1:23", "1:02:03", "83" or "83.5" -> seconds; empty -> None. Raises ValueError if it can't be read."""
    text = text.strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) > 3 or any(not p.strip() for p in parts):
        raise ValueError
    *bigger, seconds = parts
    value = float(seconds)
    if value < 0 or (bigger and value >= 60):
        raise ValueError
    for i, part in enumerate(reversed(bigger)):
        unit = int(part)
        if unit < 0 or (i == 0 and len(bigger) == 2 and unit >= 60):
            raise ValueError
        value += unit * 60 ** (i + 1)
    return value


async def youtube_dialog(on_created: Callable[[], object]) -> None:
    """ "Create track from YouTube…": link, optional start / end and name; downloads the audio and makes a track."""
    project_folder = state.project_folder
    if project_folder is None:
        return
    job = {"fraction": 0.0, "cancel": False, "running": False}

    with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full"):
        ui.label("Create track from YouTube").classes("text-lg font-bold")
        ui.label(
            "Downloads the video's audio (only the audio) and makes a track of it, or of a part of it."
        ).classes("text-sm text-grey-8")
        url = ui.input("Video link", placeholder="https://www.youtube.com/watch?v=…").classes("w-full").props(
            "autofocus clearable"
        )
        with ui.row().classes("w-full no-wrap gap-4"):
            start = ui.input("Start", placeholder="0:00").classes("flex-1").props('hint="m:ss, empty = beginning"').tooltip(
                "Where the track starts in the video: m:ss (1:23), h:mm:ss, or seconds. Empty = the beginning."
            )
            end = ui.input("End", placeholder="end of video").classes("flex-1").props('hint="m:ss, empty = end"').tooltip(
                "Where the track ends in the video: m:ss (2:45), h:mm:ss, or seconds. Empty = the end."
            )
        name = ui.input("Track name", placeholder="the video's title").classes("w-full").props(
            "hint=\"Empty = the video's title\""
        ).tooltip(
            "Empty = the video's title. Can be renamed later in the track list."
        )
        status = ui.label().classes("text-sm text-grey-8")
        progress = ui.linear_progress(show_value=False, size="8px").classes("w-full")
        error = ui.label().classes("text-sm text-negative whitespace-pre-line")
        for element in (status, progress, error):
            element.set_visibility(False)
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            cancel_button = ui.button("Cancel").props("flat")
            create_button = ui.button("Create")

    inputs = (url, start, end, name)

    def set_running(running: bool) -> None:
        job["running"] = running
        for element in (*inputs, create_button):
            element.set_enabled(not running)
        status.set_visibility(running)
        progress.set_visibility(running)
        if running:  # no closing by clicking outside / Esc while it runs: Cancel stops it
            dialog.props("persistent")
        else:
            dialog.props(remove="persistent")

    def show_error(text: str) -> None:
        error.set_text(text)
        error.set_visibility(True)

    def update_progress() -> None:
        if not job["running"]:
            return
        fraction = job["fraction"]
        progress.set_value(fraction)
        if job["cancel"]:
            status.set_text("Cancelling…")
        elif fraction >= 1:
            status.set_text("Converting…")
        else:
            status.set_text(f"Downloading… {round(fraction * 100)}%" if fraction else "Looking up the video…")

    with dialog:
        ui.timer(0.2, update_progress)

    def cancel() -> None:
        if job["running"]:
            job["cancel"] = True
            update_progress()
        else:
            dialog.close()

    async def create() -> None:
        error.set_visibility(False)
        link = (url.value or "").strip()
        if not link.startswith(("http://", "https://")):
            show_error("Paste the video's link (starting with https://).")
            return
        try:
            start_sec = parse_time(start.value or "")
        except ValueError:
            show_error('Start: use m:ss (like 1:23), h:mm:ss or seconds.')
            return
        try:
            end_sec = parse_time(end.value or "")
        except ValueError:
            show_error('End: use m:ss (like 2:45), h:mm:ss or seconds.')
            return
        if start_sec is not None and end_sec is not None and end_sec <= start_sec:
            show_error("The end must be after the start.")
            return

        job.update(fraction=0.0, cancel=False)
        set_running(True)
        update_progress()

        def on_progress(fraction: float) -> None:
            job["fraction"] = fraction

        try:
            track = await run.io_bound(
                create_track_from_youtube,
                project_folder,
                link,
                start_sec,
                end_sec,
                name.value,
                on_progress=on_progress,
                should_cancel=lambda: job["cancel"],
            )
        except YoutubeCancelled:
            set_running(False)
            dialog.close()
            ui.notify("Download cancelled: no track was made")
            return
        except Exception as e:  # bad link, private video, ffmpeg, ...
            set_running(False)
            show_error(str(e) or type(e).__name__)
            return
        set_running(False)
        dialog.close()
        ui.notify(f'Track "{track.name}" created', type="positive")
        on_created()

    cancel_button.on_click(cancel)
    create_button.on_click(create)
    url.on("keydown.enter", create)
    await dialog
    dialog.delete()
