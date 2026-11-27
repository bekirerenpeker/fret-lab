from nicegui import run, ui

from core.actions.quantize import load_quantized
from core.actions.sheet_music import (
    generate_sheet_music,
    has_sheet_music,
    load_sheet_music_settings,
    sheet_music_file,
    sheet_music_out_of_date,
)
from core.models.track import Track
from gui import state
from gui.pages.track.components.sheet_music_tab.score_view import ScoreView
NOTICE_HEIGHT_PX = 40  # the out-of-date notice + the gap under it


class SheetMusicTab(ui.column):
    """The generated score (sheet_music.musicxml) shown and played with alphaTab (its toolbar above it).
    Nothing else.

    Built the first time the tab is opened. show() runs every time it is opened (or the score was
    generated again): it shows a message until there are quantized notes / a score, and reloads the
    score when its file changed. Above the score: a notice when the quantized notes / rhythm / settings
    changed since it was generated, with "Generate again" (the last-used settings).
    """

    def __init__(self, track: Track) -> None:
        super().__init__()
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._view: ScoreView | None = None
        self._shown_version: int | None = None  # mtime of the score file shown
        self._message: str | None = None  # which message is shown
        self._notice: ui.row | None = None
        self._notice_text: ui.label | None = None
        self._again_button: ui.button | None = None
        self._again_spinner: ui.spinner | None = None

    def show(self) -> None:
        project_folder = state.project_folder
        if project_folder is None:
            return
        self.built = True
        track_id = self.track.guid
        if load_quantized(project_folder, track_id) is None:
            self._show_message("quantized")
            return
        if not has_sheet_music(project_folder, track_id):
            self._show_message("score")
            return
        version = sheet_music_file(project_folder, track_id).stat().st_mtime_ns
        if self._view is None:
            self.clear()
            self._message = None
            with self:
                self._build()
        elif version != self._shown_version:
            assert self._view is not None
            self._view.reload()
        self._shown_version = version
        self._set_notice(sheet_music_out_of_date(project_folder, track_id))

    def _set_notice(self, on: bool) -> None:
        """Show / hide the out-of-date notice; the score gives it room."""
        assert self._notice is not None and self._view is not None
        self._notice.set_visibility(on)
        self._view.style(f"height: calc(100vh - {NOTICE_HEIGHT_PX + 160 if on else 160}px)")

    def _show_message(self, which: str) -> None:
        if self._message == which:
            return
        self.clear()
        self._view = None
        self._notice = None
        self._shown_version = None
        self._message = which
        with self, ui.column().classes("w-full items-center mt-12 gap-2 text-grey-7"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("queue_music", size="md")
                if which == "quantized":
                    ui.label("No quantized notes yet: the sheet music is written from them.")
                else:
                    ui.label('No sheet music yet: use "Generate sheet music…" in the track menu (top right).')
            if which == "quantized":
                ui.label("Calculate the notes and the rhythm (track menu), then open the Quantized tab.").classes(
                    "text-sm"
                )

    def _build(self) -> None:
        with ui.row().classes(
            "w-full items-center no-wrap gap-2 px-3 py-1 rounded bg-amber-1 text-amber-10 text-sm"
        ) as self._notice:
            ui.icon("update", size="sm")
            self._notice_text = ui.label("The quantized notes or settings changed since this was made.")
            ui.space()
            self._again_spinner = ui.spinner(size="sm")
            self._again_spinner.set_visibility(False)
            self._again_button = ui.button("Generate again", on_click=self._generate_again).props(
                "flat dense no-caps color=amber-10"
            )
        self._notice.set_visibility(False)
        self._view = ScoreView(self.track.guid).classes("w-full").style("height: calc(100vh - 160px)")

    async def _generate_again(self) -> None:
        """Generate the score again with the settings it was last generated with (no dialog)."""
        project_folder = state.project_folder
        if project_folder is None or self._again_button is None or self._again_spinner is None:
            return
        button, spinner = self._again_button, self._again_spinner
        button.set_enabled(False)
        spinner.set_visibility(True)
        try:
            settings = load_sheet_music_settings(project_folder, self.track.guid)
            await run.io_bound(generate_sheet_music, project_folder, self.track.guid, settings)
        except Exception as e:  # no quantized notes any more, music21, ...
            ui.notify(f"Could not generate the sheet music: {e or type(e).__name__}", type="negative")
            return
        finally:
            button.set_enabled(True)
            spinner.set_visibility(False)
        ui.notify("Sheet music generated", type="positive")
        self.show()
