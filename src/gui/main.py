from gui import settings  # noqa: F401  first: reads settings.json (made with the defaults if missing)

from nicegui import app, ui  # noqa: E402

import gui.pages.home.page
import gui.pages.process.page
import gui.pages.track.page

if __name__ in {"__main__", "__mp_main__"}:
    app.native.window_args["maximized"] = True
    ui.run(native=True, title="FretLab")
