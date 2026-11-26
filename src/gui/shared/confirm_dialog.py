from nicegui import ui


async def confirm_delete(name: str) -> bool:
    """Ask before deleting something. True if the user clicked Delete."""
    with ui.dialog() as dialog, ui.card():
        ui.label(f'Delete "{name}"? This can\'t be undone.')
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
            ui.button("Delete", color="negative", on_click=lambda: dialog.submit(True))
    return bool(await dialog)  # None (clicked outside) counts as cancel


async def confirm_cancel(message: str, keep_label: str, cancel_label: str) -> bool:
    """Ask before cancelling a running job. True if the user clicked the cancel button."""
    with ui.dialog() as dialog, ui.card():
        ui.label(message)
        with ui.row().classes("w-full justify-end"):
            ui.button(keep_label, on_click=lambda: dialog.submit(False)).props("flat")
            ui.button(cancel_label, color="negative", on_click=lambda: dialog.submit(True))
    return bool(await dialog)  # None (clicked outside) counts as keep going
