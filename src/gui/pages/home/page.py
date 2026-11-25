from nicegui import ui

from gui.pages.home.components.project_view import project_view


@ui.page("/")
def home() -> None:
    project_view()
