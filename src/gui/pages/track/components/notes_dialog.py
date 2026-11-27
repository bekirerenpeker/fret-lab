from nicegui import ui

from core.actions.notes import notes_model
from core.models.track import Track
from core.notes.note_models import DEFAULT_MODEL, NOTE_MODELS
from gui import jobs, state


async def notes_dialog(track: Track) -> None:
    """ "Calculate notes…": pick the note model, then Calculate.

    Starts on the model the current notes were made with (the recommended one if there are none).
    """
    project_folder = state.project_folder
    if project_folder is None:
        return
    current = notes_model(project_folder, track.guid)
    chosen = {"model": current.id if current else DEFAULT_MODEL}

    with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full"):
        ui.label("Calculate notes").classes("text-lg font-bold")
        ui.label(
            "Runs a note model on this track; each region then turns its output into notes with its own "
            "settings (Notes tab)."
            + (f" Replaces the current notes (made with {current.name})." if current else "")
        ).classes("text-sm text-grey-8")

        @ui.refreshable
        def options() -> None:
            for model in NOTE_MODELS.values():
                selected = chosen["model"] == model.id
                with (
                    ui.card()
                    .props("flat bordered")
                    .classes("w-full cursor-pointer p-3" + (" bg-blue-1" if selected else ""))
                    .on("click", lambda model=model: pick(model.id))
                ):
                    with ui.row().classes("items-center no-wrap gap-2"):
                        ui.icon("radio_button_checked" if selected else "radio_button_unchecked").classes(
                            "text-primary" if selected else "text-grey-6"
                        )
                        ui.label(model.name).classes("font-medium")
                        if model.id == DEFAULT_MODEL:
                            ui.badge("recommended for guitar").props("outline color=primary")
                    ui.label(model.description).classes("text-sm text-grey-8")

        def pick(model_id: str) -> None:
            chosen["model"] = model_id
            options.refresh()

        options()
        ui.label(
            "Each model has its own region settings: switching keeps the other model's settings for later."
        ).classes("text-xs text-grey-7")
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dialog.close).props("flat")
            ui.button("Calculate", on_click=lambda: dialog.submit(chosen["model"]))

    model_id: str | None = await dialog
    if model_id is None:
        return
    try:
        jobs.start_notes(project_folder, track.guid, track.name, model_id)
    except RuntimeError as e:
        ui.notify(str(e), type="warning")
