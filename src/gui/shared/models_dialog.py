from collections.abc import Callable

from nicegui import ui

from core.model_store import store
from core.model_store.catalog import CATALOG, NOTES, RHYTHM, SEPARATION, SEPARATION_GROUPS
from gui import jobs
from gui.shared.guide import guide_button
from gui.shared.model_card import model_card


def models_dialog(on_close: Callable[[], object] | None = None) -> None:
    """The Models manager: every downloadable model (note extraction / processing / rhythm), install or delete.

    Downloads keep running when it is closed. on_close: called when it closes (pickers refresh).
    """
    with ui.dialog() as dialog, ui.card().classes("w-[48rem] max-w-full"):
        with ui.row().classes("w-full items-center no-wrap"):
            ui.label("Models").classes("text-lg font-bold")
            ui.space()
            guide_button("models")
            ui.button(icon="close", on_click=dialog.close).props("flat round dense")
        ui.label(
            "Models are downloaded here and can be deleted again. A track's notes and processed tracks stay "
            "when their model is deleted; only running it again needs it installed."
        ).classes("text-sm text-soft")

        with ui.tabs().classes("w-full").props("align=left") as tabs:
            notes_tab = ui.tab("Note extraction")
            separation_tab = ui.tab("Processing")
            rhythm_tab = ui.tab("Rhythm")

        @ui.refreshable
        def note_cards() -> None:
            for model in CATALOG.values():
                if model.kind == NOTES:
                    model_card(model, refresh)

        @ui.refreshable
        def separation_cards() -> None:
            for group in SEPARATION_GROUPS:
                ui.label(group).classes("text-sm font-bold text-soft mt-2")
                for model in CATALOG.values():
                    if model.kind == SEPARATION and model.group == group:
                        model_card(model, refresh)

        @ui.refreshable
        def rhythm_cards() -> None:
            for model in CATALOG.values():
                if model.kind == RHYTHM:
                    model_card(model, refresh)

        def refresh() -> None:
            note_cards.refresh()
            separation_cards.refresh()
            rhythm_cards.refresh()

        with ui.tab_panels(tabs, value=notes_tab).classes("w-full").style("height: 60vh"):
            with ui.tab_panel(notes_tab).classes("gap-2 p-1"):
                ui.input(
                    "Hugging Face token (only for models that need access)",
                    value=store.load_token(),
                    password=True,
                    password_toggle_button=True,
                ).classes("w-full").on("blur", lambda e: store.save_token(e.sender.value))
                note_cards()
            with ui.tab_panel(separation_tab).classes("gap-2 p-1"):
                separation_cards()
            with ui.tab_panel(rhythm_tab).classes("gap-2 p-1"):
                rhythm_cards()

        # progress of running downloads (they also change the cards when they end)
        seen = {"version": jobs.version}

        def tick() -> None:
            if jobs.version != seen["version"] or any(d.state == jobs.RUNNING for d in jobs.downloads.values()):
                seen["version"] = jobs.version
                refresh()

        ui.timer(0.5, tick)

    def closed() -> None:
        dialog.delete()
        if on_close:
            on_close()

    dialog.on("hide", closed)
    dialog.open()
