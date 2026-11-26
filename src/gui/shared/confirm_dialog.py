from nicegui import ui


async def confirm(message: str, yes_label: str, no_label: str = "Cancel") -> bool:
    """Ask before doing something. True if the user clicked the yes button.

    Clicking outside the dialog counts as no.
    """
    with ui.dialog() as dialog, ui.card():
        ui.label(message)
        with ui.row().classes("w-full justify-end"):
            ui.button(no_label, on_click=lambda: dialog.submit(False)).props("flat")
            ui.button(yes_label, color="negative", on_click=lambda: dialog.submit(True))
    return bool(await dialog)


async def confirm_delete(name: str) -> bool:
    """Ask before deleting something. True if the user clicked Delete."""
    return await confirm(f'Delete "{name}"? This can\'t be undone.', "Delete")


async def confirm_cancel(message: str, keep_label: str, cancel_label: str) -> bool:
    """Ask before cancelling a running job. True if the user clicked the cancel button."""
    return await confirm(message, cancel_label, no_label=keep_label)
