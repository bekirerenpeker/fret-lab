from nicegui import run, ui

from core.actions.fretting import fretting_out_of_date, load_fretting
from core.actions.quantize import load_quantized
from core.actions.tab import generate_tab, has_tab, load_tab_settings, tab_file, tab_out_of_date
from core.models.track import Track
from gui import state
from gui.pages.track.components.part_picker import PartPicker
from gui.pages.track.components.sheet_music_tab.score_view import ScoreView
from gui.pages.track.components.track_actions import EMPTY_CLASSES, TrackActions, action_button, go_button, inputs_ready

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

    def __init__(self, track: Track, actions: TrackActions | None = None) -> None:
        super().__init__()
        self.actions = actions  # the empty tab's buttons (the track menu's dialogs)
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
        if not inputs_ready(self.track):  # no notes / rhythm: no fretting can be made yet
            self._show_message("fretting", for_part)
            return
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
            "w-full items-center no-wrap gap-2 px-3 py-1 rounded bg-warn-bg text-warn text-sm"
        ) as self._notice:
            ui.icon("update", size="sm")
            self._notice_text = ui.label()
            ui.space()
            self._again_spinner = ui.spinner(size="sm")
            self._again_spinner.set_visibility(False)
            self._again_button = ui.button("Generate again", on_click=self._generate_again).props(
                "flat dense no-caps color=warn"
            )
        self._notice.set_visibility(False)
        self._view = ScoreView(self.track.guid, part_id, tab=True).classes("w-full")

    def _set_notice(self, text: str | None, again: bool) -> None:
        """Show (with this text, with / without "Generate again") or hide the notice; the tab gives it room."""
        assert self._notice is not None and self._notice_text is not None and self._view is not None
        assert self._again_button is not None
        self._notice.set_visibility(text is not None)
        self._notice_text.set_text(text or "")
        self._again_button.set_visibility(again)
        self._view.fit()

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
        with self._body, ui.column().classes(EMPTY_CLASSES):
            with ui.row().classes("items-center gap-2"):
                ui.icon("queue_music", size="md")
                if which == "off":
                    ui.label("Every part is switched off: switch one on in the Quantized tab.")
                elif which == "fretting":
                    ui.label(f"No fretting{for_part} yet: the tab is written from it.")
                else:
                    ui.label(f"No tab{for_part} yet.")
            if which == "fretting":
                go_button(self.actions, "Fretting")
            elif which == "off":
                go_button(self.actions, "Quantized")
            elif self.actions:
                action_button("Generate tab…", "queue_music", self.actions.generate_tab)
