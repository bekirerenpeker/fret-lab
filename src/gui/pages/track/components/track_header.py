from nicegui import ui

from core.models.track import Track


def track_header(track: Track) -> None:
    with ui.row().classes("w-full items-center"):
        ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")).props(
            "flat round dense"
        )
        ui.label(track.name).classes("text-2xl font-bold")
        ui.space()  # pushes the menu to the far right
        with ui.button(icon="menu").props("flat"), ui.menu():
            ui.menu_item("Process audio…", on_click=lambda: ui.navigate.to(f"/track/{track.guid}/process"))
