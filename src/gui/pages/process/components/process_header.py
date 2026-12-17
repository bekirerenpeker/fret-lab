from nicegui import ui

from core.models.track import Track
from gui.shared.guide import guide_button


def process_header(track: Track) -> None:
    with ui.row().classes("w-full items-center"):
        ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to(f"/track/{track.guid}")).props(
            "flat round dense"
        )
        ui.label(f"Processing — {track.name}").classes("text-2xl font-bold")
        ui.space()
        guide_button("process")
