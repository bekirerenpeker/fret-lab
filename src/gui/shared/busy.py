"""The app's "working on it" mark: a small spinner with a short text ("Updating…", "Cancelling…"). Shown when
something takes a moment after a click, so it is clear the click was picked up."""

from nicegui import ui


def busy_label(text: str = "Updating…") -> ui.row:
    """A spinner + text (bind its visibility to show it only while busy)."""
    with ui.row().classes("items-center no-wrap gap-2") as row:
        ui.spinner(size="sm")
        ui.label(text).classes("text-xs text-soft")
    return row
