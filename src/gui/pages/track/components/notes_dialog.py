from nicegui import ui

from core.actions.notes import load_generation, notes_model
from core.model_store.catalog import CATALOG
from core.models.track import Track
from core.notes.note_models import DEFAULT_MODEL, installed_models
from gui import jobs, state
from gui.pages.process.components.settings_form import settings_form
from gui.shared.model_card import good_for_row
from gui.shared.models_dialog import models_dialog


async def notes_dialog(track: Track) -> None:
    """ "Calculate notes…": pick the note model (and its generation settings, if it has any), then Calculate.

    Only installed models are listed ("Get more models…" opens the Models manager). Starts on the model
    the current notes were made with (else the recommended one, else the first).
    """
    project_folder = state.project_folder
    if project_folder is None:
        return
    current = notes_model(project_folder, track.guid)
    chosen = {"model": current.id if current else DEFAULT_MODEL}
    generation = load_generation(project_folder, track.guid)  # model id -> settings (start: the last used)

    def available() -> list:
        models = installed_models()
        if chosen["model"] not in [m.id for m in models]:
            ids = [m.id for m in models]
            chosen["model"] = DEFAULT_MODEL if DEFAULT_MODEL in ids else ids[0]
        return models

    with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full"):
        ui.label("Calculate notes").classes("text-lg font-bold")
        ui.label(
            "Runs a note model on this track; each region then turns its output into notes with its own "
            "settings (Notes tab)."
            + (f" Replaces the current notes (made with {current.name})." if current else "")
        ).classes("text-sm text-grey-8")

        @ui.refreshable
        def options() -> None:
            for model in available():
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
                    good_for_row(CATALOG[model.catalog_id])
                if selected and model.generation is not None:
                    with ui.column().classes("w-full gap-2 px-3"):

                        def changed(values: dict, model_id: str = model.id) -> None:
                            generation[model_id] = values

                        settings_form(
                            model.generation,
                            generation.get(model.id, {}),
                            changed,
                            on_reset=lambda model_id=model.id: generation.pop(model_id, None),
                        )

        def pick(model_id: str) -> None:
            chosen["model"] = model_id
            options.refresh()

        options()
        ui.link("Get more models…").classes("text-sm cursor-pointer").on(
            "click", lambda: models_dialog(on_close=options.refresh)
        )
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
        jobs.start_notes(project_folder, track.guid, track.name, model_id, generation.get(model_id, {}))
    except RuntimeError as e:
        ui.notify(str(e), type="warning")
