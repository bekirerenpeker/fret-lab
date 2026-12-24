from nicegui import run, ui

from core.actions.track import (
    delete_track,
    get_tracks_in_project,
    load_track_metadata,
    save_track_metadata,
    set_track_order,
)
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
        track = load_track_metadata(state.project_folder, track.guid)  # as saved now (its order may have changed)
        track.name = new_name.strip()
        save_track_metadata(state.project_folder, track)
        track_list.refresh()


async def _delete(track: Track) -> None:
    busy = jobs.jobs.get(track.guid) if jobs.is_running(track.guid) else jobs.light_running(track.guid)
    if busy:
        doing = busy.doing_text
        ui.notify(f"This track is {doing}: it can't be deleted now", type="warning")
        return
    if not (await confirm_delete(track.name) and state.project_folder):
        return
    _deleting.add(track.guid)
    track_list.refresh()  # its card: "Deleting…"
    try:
        await run.io_bound(delete_track, state.project_folder, track.guid)  # many stems / previews: a moment
    except OSError as e:
        ui.notify(f"Could not delete: {e}", type="negative")
    finally:
        _deleting.discard(track.guid)
    track_list.refresh()


_deleting: set[str] = set()  # ids of the tracks being deleted


def _open(track: Track, button: ui.button) -> None:
    job = jobs.job_of_kind(track.guid, jobs.PROCESSING)
    # the page takes a moment to build (waveform peaks): a spinner in the button meanwhile
    button.props("loading")
    if job and job.state == jobs.RUNNING:  # being processed: go to its running view
        ui.navigate.to(f"/track/{track.guid}/process")
        return
    ui.navigate.to(f"/track/{track.guid}")


def _job_status(track: Track) -> None:
    """Spinner + "Processing n/N" / "Calculating notes…" / ... while a job runs, a red badge if it failed."""
    light = jobs.light_running(track.guid)
    if light is not None:  # sheet music / fretting / tab
        ui.spinner(size="sm")
        ui.label(light.status_text).classes("text-sm text-muted")
    job = jobs.jobs.get(track.guid)
    if job is None:
        return
    if job.state == jobs.RUNNING:
        ui.spinner(size="sm")
        ui.label().classes("text-sm text-muted").bind_text_from(job, "status_text")
    elif job.state == jobs.FAILED:
        with ui.badge(f"{job.name} failed", color="negative"):
            ui.tooltip(job.error or "")


_dragged: str | None = None  # id of the track card being dragged


def _drag_start(track_id: str) -> None:
    global _dragged
    _dragged = track_id


def _drop(target_id: str) -> None:
    """The dragged track takes the place of the one it was dropped on (the others move up / down)."""
    global _dragged
    dragged, _dragged = _dragged, None
    if state.project_folder is None or dragged is None or dragged == target_id:
        return
    ids = [t.guid for t in get_tracks_in_project(state.project_folder)]
    if dragged not in ids or target_id not in ids:
        return
    place = ids.index(target_id)
    ids.remove(dragged)
    ids.insert(place, dragged)
    set_track_order(state.project_folder, ids)
    track_list.refresh()


@ui.refreshable
def track_card(track: Track) -> None:
    with (
        ui.card().props("bordered draggable").classes("p-4 w-full") as card,
        ui.row().classes("w-full items-center"),
    ):
        ui.icon("drag_indicator", size="sm").classes("text-faint cursor-move").tooltip("Drag to reorder")
        ui.label(track.name).classes("text-lg font-bold")
        deleting = track.guid in _deleting
        if deleting:
            ui.spinner(size="sm")
            ui.label("Deleting…").classes("text-sm text-muted")
        else:
            _job_status(track)
        ui.space()
        edit_button = ui.button(icon="edit", on_click=lambda: _rename(track)).props(
            "flat round dense"
        )
        delete_button = ui.button(icon="delete", on_click=lambda: _delete(track)).props(
            "flat round dense"
        )
        if jobs.is_running(track.guid) or jobs.light_running(track.guid) or deleting:
            delete_button.disable()
        if deleting:
            edit_button.disable()
        open_button = ui.button(icon="arrow_forward").props("flat round dense")
        open_button.on_click(lambda: _open(track, open_button))
    card.on("dragstart", lambda: _drag_start(track.guid))
    card.on("dragover.prevent", js_handler="() => {}")  # lets it be dropped on (no round trip per move)
    card.on("drop", lambda: _drop(track.guid))


@ui.refreshable
def track_list() -> None:
    if state.project_folder is None:
        ui.label("No project open")
        return
    with ui.column().classes("gap-4 w-full"):
        for track in get_tracks_in_project(state.project_folder):
            track_card(track)
