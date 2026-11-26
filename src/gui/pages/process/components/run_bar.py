from collections.abc import Callable

from nicegui import ui

from gui import jobs


def run_bar(on_run: Callable[[], None]) -> None:
    """The Run button at the bottom of the page; disabled while any track is being processed."""
    other = jobs.running_job()
    with ui.row().classes("w-full items-center justify-end mt-4 mb-8"):
        if other:
            ui.label(f'Wait: "{other.track_name}" is {other.doing_text}').classes("text-sm text-grey-7")
        button = ui.button("Run", icon="play_arrow", on_click=on_run).props("size=lg")
        if other:
            button.disable()
