"""Starts FretLab:  python -m gui.main  (from src/; commands/windows/run.bat does this).

  --dev   auto-reload: the app restarts by itself when a .py file changes (slower start: an extra process).

The app window runs in its own process, which imports this module again (as __mp_main__). Only the light
imports are at the top (the window needs the PDF exporter); the pages (with torch, music21, ...) are imported
only where the server runs, so the window process starts fast.
"""

import sys

from gui import settings  # noqa: F401  first: reads settings.json (made with the defaults if missing)

from nicegui import app, ui  # noqa: E402

import gui.pdf_export  # noqa: E402, F401  the window's PDF exporter (needed in the window process too)

DEV = "--dev" in sys.argv  # child processes get the same argv

# the server: this process, or with --dev the reloader's server process (__mp_main__ too)
if __name__ == "__main__" or (DEV and __name__ == "__mp_main__"):
    import gui.pages.home.page  # noqa: F401
    import gui.pages.process.page  # noqa: F401
    import gui.pages.track.page  # noqa: F401

if __name__ in {"__main__", "__mp_main__"}:
    app.native.window_args["maximized"] = True
    ui.run(native=True, title="FretLab", reload=DEV)
