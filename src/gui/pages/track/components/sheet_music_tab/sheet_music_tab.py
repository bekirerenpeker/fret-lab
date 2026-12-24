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
from gui.pages.track.components.track_actions import EMPTY_CLASSES, TrackActions, action_button, input_buttons, missing_inputs


class SheetMusicTab(ui.column):
    """The generated score (sheet_music.musicxml) of one part shown and played with alphaTab (its toolbar above
    it). Above it, the Part dropdown (when there are several parts).

    Built the first time the tab is opened. show() runs every time it is opened (or the score was
    generated again, or another part picked): it shows a message until there are quantized notes / a score,
    and reloads the score when its file (or the part) changed. Above the score: a notice when the part's
    quantized notes / rhythm / settings changed since it was generated, with "Generate again" (that part's
    last-used settings).
    """

    def __init__(self, track: Track, actions: TrackActions | None = None) -> None:
        super().__init__()
        self.actions = actions  # the empty tab's buttons (the track menu's dialogs)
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

    def _set_notice(self, on: bool) -> None:
        """Show / hide the out-of-date notice; the score gives it room (fills the window below it)."""
        assert self._notice is not None and self._view is not None
        self._notice.set_visibility(on)
        self._view.fit()

    def _show_message(self, which: str, for_part: str = "") -> None:
        key = which + for_part + (str(missing_inputs(self.track)) if which == "quantized" else "")
        if self._message == key:
            return
        self._body.clear()
        self._view = None
        self._notice = None
        self._shown = None
        self._message = key
        with self._body, ui.column().classes(EMPTY_CLASSES):
            with ui.row().classes("items-center gap-2"):
                ui.icon("queue_music", size="md")
                if which == "quantized":
                    ui.label("No quantized notes yet: the sheet music is written from them.")
                elif which == "off":
                    ui.label("Every part is switched off: switch one on in the Quantized tab.")
                else:
                    ui.label(f"No sheet music{for_part} yet.")
            if which == "quantized":
                ui.label("It needs the notes and the rhythm.").classes("text-sm")
                input_buttons(self.track, self.actions)
            elif which != "off" and self.actions:
                action_button("Generate sheet music…", "queue_music", self.actions.generate_sheet_music)

    def _build(self, part_id: str) -> None:
        with ui.row().classes(
            "w-full items-center no-wrap gap-2 px-3 py-1 rounded bg-warn-bg text-warn text-sm"
        ) as self._notice:
            ui.icon("update", size="sm")
            self._notice_text = ui.label("The quantized notes or settings changed since this was made.")
            ui.space()
            self._again_spinner = ui.spinner(size="sm")
            self._again_spinner.set_visibility(False)
            self._again_button = ui.button("Generate again", on_click=self._generate_again).props(
                "flat dense no-caps color=warn"
            )
        self._notice.set_visibility(False)
        self._view = ScoreView(self.track.guid, part_id).classes("w-full")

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
