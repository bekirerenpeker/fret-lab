from nicegui import ui

from gui import theme
from gui.pages.home.components.project_view import project_view


@ui.page("/")
def home() -> None:
    theme.setup()
    project_view()
