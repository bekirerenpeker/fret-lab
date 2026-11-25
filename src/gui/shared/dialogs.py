import webview
from nicegui import app, ui

# File filters for the OS file picker, format: "Description (*.ext1;*.ext2)"
MEDIA_FILE_TYPES: tuple[str, ...] = (
    "Media files (*.mp3;*.wav;*.flac;*.ogg;*.opus;*.m4a;*.aac;*.wma;*.aiff;*.mp4;*.mkv;*.webm;*.mov;*.avi)",
    "All files (*.*)",
)


def _native_window():
    """The native window, or None (with a warning) when not running in native mode."""
    if app.native.main_window is None:
        ui.notify("File dialogs only work in native mode", type="warning")
    return app.native.main_window


async def pick_folder() -> str | None:
    """Open the OS folder picker. None if cancelled."""
    window = _native_window()
    if window is None:
        return None
    result = await window.create_file_dialog(webview.FileDialog.FOLDER)
    return result[0] if result else None


async def pick_file(file_types: tuple[str, ...] = ()) -> str | None:
    """Open the OS file picker for one file. None if cancelled."""
    window = _native_window()
    if window is None:
        return None
    result = await window.create_file_dialog(webview.FileDialog.OPEN, file_types=file_types)
    return result[0] if result else None
