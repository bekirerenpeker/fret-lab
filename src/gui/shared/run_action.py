from collections.abc import Callable
from typing import Any

from nicegui import run, ui


async def run_action(
    message: str,
    fn: Callable[..., Any],
    *args: Any,
    on_done: Callable[[], object] | None = None,
) -> None:
    """Run fn(*args) in the background with a spinner notification.

    Shows an error notification if it fails, calls on_done() if it succeeds.
    """
    notification = ui.notification(message, spinner=True, timeout=None)
    try:
        await run.io_bound(fn, *args)  # off the UI thread, so the window stays responsive
    except Exception as e:
        ui.notify(f"Failed: {e}", type="negative", multi_line=True)
        return
    finally:
        notification.dismiss()
    if on_done is not None:
        on_done()
