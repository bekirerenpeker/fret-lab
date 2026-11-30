from nicegui import run, ui

from core.actions.fretting import fretting_out_of_date, load_fretting
from core.actions.quantize import load_quantized
from core.actions.tab import generate_tab, has_tab, load_tab_settings, tab_file, tab_out_of_date
from core.models.track import Track
from gui import state
from gui.pages.track.components.part_picker import PartPicker
from gui.pages.track.components.sheet_music_tab.score_view import ScoreView

NOTICE_HEIGHT_PX = 40  # the out-of-date notice + the gap under it
PICKER_HEIGHT_PX = 48  # the Part dropdown, when shown
FRETTING_OLD_TEXT = "The fretting is out of date: calculate it again in the Fretting tab."
TAB_OLD_TEXT = "The fretting or settings changed since this was made."


class TabSheetTab(ui.column):
    """The generated tab (tab.musicxml) of one part shown and played with alphaTab, as the Sheet Music tab
    (same toolbar, plus Tab + notation / Tab only). Above it, the Part dropdown (when there are several parts).

    Built the first time the tab is opened. show() runs every time it is opened (or the tab was generated
    again, or another part picked): it shows a message until there is a fretting / a tab, and reloads the tab
    when its file (or the part) changed. Above the tab: a notice when the part's fretting itself is out of
    date (it has to be calculated again first), else when the fretting / rhythm / settings changed since the
    tab was generated, with "Generate again" (that part's last-used settings).
    """

    def __init__(self, track: Track) -> None:
        super().__init__()
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._view: ScoreView | None = None
        self._shown: tuple[str, int] | None = None  # (part id, mtime of the tab file) shown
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
        if part is None and load_quantized(project_folder, track_id) is not None:
            self._show_message("off")
            return
        if part is None or load_fretting(project_folder, track_id, part.id) is None:
            self._show_message("fretting", for_part)
            return
        self._part_id = part.id
        if not has_tab(project_folder, track_id, part.id):
            self._show_message("tab", for_part)
            return
        shown = (part.id, tab_file(project_folder, track_id, part.id).stat().st_mtime_ns)
        if self._view is None:
            self._body.clear()
            self._message = None
            with self._body:
                self._build(part.id)
        elif shown != self._shown:
            assert self._view is not None
            self._view.reload(part.id)
        self._shown = shown
        if fretting_out_of_date(project_folder, track_id, part.id):
            self._set_notice(FRETTING_OLD_TEXT, again=False)
        elif tab_out_of_date(project_folder, track_id, part.id):
            self._set_notice(TAB_OLD_TEXT, again=True)
        else:
            self._set_notice(None, again=False)

    def _build(self, part_id: str) -> None:
        with ui.row().classes(
            "w-full items-center no-wrap gap-2 px-3 py-1 rounded bg-amber-1 text-amber-10 text-sm"
        ) as self._notice:
            ui.icon("update", size="sm")
            self._notice_text = ui.label()
            ui.space()
            self._again_spinner = ui.spinner(size="sm")
            self._again_spinner.set_visibility(False)
            self._again_button = ui.button("Generate again", on_click=self._generate_again).props(
                "flat dense no-caps color=amber-10"
            )
        self._notice.set_visibility(False)
        self._view = ScoreView(self.track.guid, part_id, tab=True).classes("w-full").style(self._height(False))

    def _height(self, notice: bool) -> str:
        used = 160 + (NOTICE_HEIGHT_PX if notice else 0) + (PICKER_HEIGHT_PX if self._picker.select.visible else 0)
        return f"height: calc(100vh - {used}px)"

    def _set_notice(self, text: str | None, again: bool) -> None:
        """Show (with this text, with / without "Generate again") or hide the notice; the tab gives it room."""
        assert self._notice is not None and self._notice_text is not None and self._view is not None
        assert self._again_button is not None
        self._notice.set_visibility(text is not None)
        self._notice_text.set_text(text or "")
        self._again_button.set_visibility(again)
        self._view.style(self._height(text is not None))

    async def _generate_again(self) -> None:
        """Generate the shown part's tab again with the settings it was last generated with (no dialog)."""
        project_folder, part_id = state.project_folder, self._part_id
        if project_folder is None or part_id is None or self._again_button is None or self._again_spinner is None:
            return
        button, spinner = self._again_button, self._again_spinner
        button.set_enabled(False)
        spinner.set_visibility(True)
        try:
            settings = load_tab_settings(project_folder, self.track.guid, part_id)
            await run.io_bound(generate_tab, project_folder, self.track.guid, settings, part_id)
        except Exception as e:  # no fretting / quantized notes any more, music21, ...
            ui.notify(f"Could not generate the tab: {e or type(e).__name__}", type="negative")
            return
        finally:
            button.set_enabled(True)
            spinner.set_visibility(False)
        ui.notify("Tab generated", type="positive")
        self.show()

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
                if which == "off":
                    ui.label("Every part is switched off: switch one on in the Quantized tab.")
                elif which == "fretting":
                    ui.label(f"No fretting{for_part} yet: the tab is written from it.")
                else:
                    ui.label(f'No tab{for_part} yet: use "Generate tab…" in the track menu (top right).')
            if which == "fretting":
                ui.label('Use "Calculate fretting…" in the track menu (top right) first.').classes("text-sm")
