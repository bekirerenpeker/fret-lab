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
from gui.pages.track.components.part_picker import PartPicker
from gui.pages.track.components.sheet_music_tab.score_view import ScoreView

NOTICE_HEIGHT_PX = 40  # the out-of-date notice + the gap under it
PICKER_HEIGHT_PX = 48  # the Part dropdown, when shown


class SheetMusicTab(ui.column):
    """The generated score (sheet_music.musicxml) of one part shown and played with alphaTab (its toolbar above
    it). Above it, the Part dropdown (when there are several parts).

    Built the first time the tab is opened. show() runs every time it is opened (or the score was
    generated again, or another part picked): it shows a message until there are quantized notes / a score,
    and reloads the score when its file (or the part) changed. Above the score: a notice when the part's
    quantized notes / rhythm / settings changed since it was generated, with "Generate again" (that part's
    last-used settings).
    """

    def __init__(self, track: Track) -> None:
        super().__init__()
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._view: ScoreView | None = None
        self._shown: tuple[str, int] | None = None  # (part id, mtime of the score file) shown
        self._message: str | None = None  # which message is shown
        self._notice: ui.row | None = None
        self._notice_text: ui.label | None = None
        self._again_button: ui.button | None = None
        self._again_spinner: ui.spinner | None = None
        self._part_id: str | None = None  # the part shown
        with self:
            self._picker = PartPicker(track.guid, self.show)
            self._body = ui.column().classes("w-full gap-2")

    def show(self) -> None:
        project_folder = state.project_folder
        if project_folder is None:
            return
        self.built = True
        track_id = self.track.guid
        part, for_part = self._picker.update(project_folder)
        if load_quantized(project_folder, track_id) is None:
            self._show_message("quantized")
            return
        if part is None:
            self._show_message("off")
            return
        self._part_id = part.id
        if not has_sheet_music(project_folder, track_id, part.id):
            self._show_message("score", for_part)
            return
        shown = (part.id, sheet_music_file(project_folder, track_id, part.id).stat().st_mtime_ns)
        if self._view is None:
            self._body.clear()
            self._message = None
            with self._body:
                self._build(part.id)
        elif shown != self._shown:
            assert self._view is not None
            self._view.reload(part.id)
        self._shown = shown
        self._set_notice(sheet_music_out_of_date(project_folder, track_id, part.id))

    def _height(self, notice: bool) -> str:
        used = 160 + (NOTICE_HEIGHT_PX if notice else 0) + (PICKER_HEIGHT_PX if self._picker.select.visible else 0)
        return f"height: calc(100vh - {used}px)"

    def _set_notice(self, on: bool) -> None:
        """Show / hide the out-of-date notice; the score gives it room."""
        assert self._notice is not None and self._view is not None
        self._notice.set_visibility(on)
        self._view.style(self._height(on))

    def _show_message(self, which: str, for_part: str = "") -> None:
        if self._message == which + for_part:
            return
        self._body.clear()
        self._view = None
        self._notice = None
        self._shown = None
        self._message = which + for_part
        with self._body, ui.column().classes("w-full items-center mt-12 gap-2 text-grey-7"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("queue_music", size="md")
                if which == "quantized":
                    ui.label("No quantized notes yet: the sheet music is written from them.")
                elif which == "off":
                    ui.label("Every part is switched off: switch one on in the Quantized tab.")
                else:
                    ui.label(f'No sheet music{for_part} yet: use "Generate sheet music…" in the track menu (top right).')
            if which == "quantized":
                ui.label("Calculate the notes and the rhythm (track menu), then open the Quantized tab.").classes(
                    "text-sm"
                )

    def _build(self, part_id: str) -> None:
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
        self._view = ScoreView(self.track.guid, part_id).classes("w-full").style(self._height(False))

    async def _generate_again(self) -> None:
        """Generate the shown part's score again with the settings it was last generated with (no dialog)."""
        project_folder, part_id = state.project_folder, self._part_id
        if project_folder is None or part_id is None or self._again_button is None or self._again_spinner is None:
            return
        button, spinner = self._again_button, self._again_spinner
        button.set_enabled(False)
        spinner.set_visibility(True)
        try:
            settings = load_sheet_music_settings(project_folder, self.track.guid, part_id)
            await run.io_bound(generate_sheet_music, project_folder, self.track.guid, settings, part_id)
        except Exception as e:  # no quantized notes any more, music21, ...
            ui.notify(f"Could not generate the sheet music: {e or type(e).__name__}", type="negative")
            return
        finally:
            button.set_enabled(True)
            spinner.set_visibility(False)
        ui.notify("Sheet music generated", type="positive")
        self.show()
