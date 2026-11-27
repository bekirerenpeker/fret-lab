from nicegui import ui

from core.actions.quantize import load_quantized
from core.actions.sheet_music import has_sheet_music, sheet_music_file
from core.models.track import Track
from gui import state
from gui.pages.track.components.sheet_music_tab.score_view import ScoreView

class SheetMusicTab(ui.column):
    """The generated score (sheet_music.musicxml) shown and played with alphaTab (its toolbar above it).
    Nothing else.

    Built the first time the tab is opened. show() runs every time it is opened (or the score was
    generated again): it shows a message until there are quantized notes / a score, and reloads the
    score when its file changed.
    """

    def __init__(self, track: Track) -> None:
        super().__init__()
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._view: ScoreView | None = None
        self._shown_version: int | None = None  # mtime of the score file shown
        self._message: str | None = None  # which message is shown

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

    def _show_message(self, which: str) -> None:
        if self._message == which:
            return
        self.clear()
        self._view = None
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
        self._view = ScoreView(self.track.guid).classes("w-full").style("height: calc(100vh - 160px)")
