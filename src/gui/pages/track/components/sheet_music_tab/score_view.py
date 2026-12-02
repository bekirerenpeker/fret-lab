import mimetypes
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app, ui

import gui.pdf_export  # noqa: F401  (gives the app's window its PDF exporter)
from core.actions.sheet_music import sheet_music_file
from core.actions.tab import tab_file
from core.actions.track import track_exists
from gui import state

ALPHATAB_FOLDER = Path(__file__).resolve().parents[4] / "static" / "alphatab"  # gui/static/alphatab
mimetypes.add_type("text/javascript", ".mjs")  # Windows may map .mjs to something else: modules need JS
app.add_static_files("/alphatab", ALPHATAB_FOLDER)


def _musicxml_response(file: Path, missing: str) -> FileResponse:
    if not file.is_file():
        raise HTTPException(status_code=404, detail=missing)
    return FileResponse(file, media_type="application/vnd.recordare.musicxml+xml", headers={"Cache-Control": "no-store"})


def _check_track(track_id: str) -> str:
    if state.project_folder is None or not track_exists(state.project_folder, track_id):
        raise HTTPException(status_code=404, detail="Track not found")
    return state.project_folder


def _part_file(file, track_id: str, part_id: str) -> Path:
    try:
        return file(_check_track(track_id), track_id, part_id)
    except ValueError:  # not a part id
        raise HTTPException(status_code=404, detail="Part not found") from None


@app.get("/track-sheet-music/{track_id}/{part_id}")
def _track_sheet_music(track_id: str, part_id: str) -> FileResponse:
    """Serves the score (MusicXML) of a track's part from the currently open project."""
    return _musicxml_response(_part_file(sheet_music_file, track_id, part_id), "No sheet music yet")


@app.get("/track-tab/{track_id}/{part_id}")
def _track_tab(track_id: str, part_id: str) -> FileResponse:
    """Serves the tab (MusicXML) of a track's part from the currently open project."""
    return _musicxml_response(_part_file(tab_file, track_id, part_id), "No tab yet")


class ScoreView(ui.element, component="score_view.js"):
    """The score of one of the track's parts rendered and played by alphaTab: a toolbar (play / pause, stop, position, speed,
    loop, metronome, count-in, volume, zoom, layout, Export PDF) above the score, which scrolls inside its own
    box. All of it runs in the browser.

    tab=False: the sheet music (standard notation). tab=True: the tab, plus a switch Tab + notation / Tab
    only; it plays from the strings and frets (alphaTab works the pitch out from them, the tuning and capo).
    """

    def __init__(self, track_id: str, part_id: str, tab: bool = False) -> None:
        super().__init__()
        self._track_id = track_id
        self._part_id = part_id
        self._file = tab_file if tab else sheet_music_file
        self._route = "track-tab" if tab else "track-sheet-music"
        self._props["tab"] = tab
        self.on("pdf_exported", self._pdf_exported)
        self.reload()

    def _pdf_exported(self, e) -> None:
        result = e.args or {}
        if result.get("path"):
            ui.notify(f"PDF saved: {result['path']}", type="positive")
        elif result.get("error"):
            ui.notify(f"Could not save the PDF: {result['error']}", type="negative", multi_line=True)

    def fit(self) -> None:
        """Size it to fill the window from where it starts down (after something above it appeared / went)."""
        self.run_method("fit")

    def reload(self, part_id: str | None = None) -> None:
        """Load the score file again (after it was generated again), or another part's (part_id)."""
        assert state.project_folder is not None
        if part_id is not None:
            self._part_id = part_id
        file = self._file(state.project_folder, self._track_id, self._part_id)
        version = file.stat().st_mtime_ns if file.is_file() else 0
        self._props["url"] = f"/{self._route}/{self._track_id}/{self._part_id}?v={version}"
