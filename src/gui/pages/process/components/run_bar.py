from collections.abc import Callable

from nicegui import ui

from gui import jobs


def run_bar(on_run: Callable[[], None]) -> None:
    """The Run button, fixed at the bottom right of the window (no scrolling down to it); disabled while any
    track is being processed."""
    other = jobs.running_job()
    ui.element("div").classes("h-24")  # room at the end of the page: the button doesn't cover the last card
    with ui.page_sticky(position="bottom-right", x_offset=32, y_offset=32):
        with ui.row().classes("items-center no-wrap gap-3"):
            if other:
                ui.label(f'Wait: "{other.track_name}" is {other.doing_text}').classes(
                    "text-sm text-muted bg-card rounded-full px-3 py-1 shadow"
                )
            button = ui.button("Run", icon="play_arrow", on_click=on_run).props("size=lg rounded push")
            if other:
                button.disable()
