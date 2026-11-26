from nicegui import app, ui

import gui.pages.home.page
import gui.pages.process.page
import gui.pages.track.page

if __name__ in {"__main__", "__mp_main__"}:
    app.native.window_args["maximized"] = True
    ui.run(native=True, title="FretLab")
