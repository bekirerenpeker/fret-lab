from nicegui import run, ui

from core.actions.fretting import fretting_out_of_date, load_fretting
from core.actions.tab import generate_tab, has_tab, load_tab_settings, tab_file, tab_out_of_date
from core.models.track import Track
from gui import state
from gui.pages.track.components.sheet_music_tab.score_view import ScoreView

NOTICE_HEIGHT_PX = 40  # the out-of-date notice + the gap under it
FRETTING_OLD_TEXT = "The fretting is out of date: calculate it again in the Fretting tab."
TAB_OLD_TEXT = "The fretting or settings changed since this was made."


class TabSheetTab(ui.column):
    """The generated tab (tab.musicxml) shown and played with alphaTab, as the Sheet Music tab (same
    toolbar, plus Tab + notation / Tab only).

    Built the first time the tab is opened. show() runs every time it is opened (or the tab was generated
    again): it shows a message until there is a fretting / a tab, and reloads the tab when its file changed.
    Above the tab: a notice when the fretting itself is out of date (it has to be calculated again first),
    else when the fretting / rhythm / settings changed since the tab was generated, with "Generate again"
    (the last-used settings).
    """

    def __init__(self, track: Track) -> None:
        super().__init__()
        self.classes("w-full gap-2")
        self.track = track
        self.built = False  # show() ran at least once
        self._view: ScoreView | None = None
        self._shown_version: int | None = None  # mtime of the tab file shown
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
        if load_fretting(project_folder, track_id) is None:
            self._show_message("fretting")
            return
        if not has_tab(project_folder, track_id):
            self._show_message("tab")
            return
        version = tab_file(project_folder, track_id).stat().st_mtime_ns
        if self._view is None:
            self.clear()
            self._message = None
            with self:
                self._build()
        elif version != self._shown_version:
            assert self._view is not None
            self._view.reload()
        self._shown_version = version
        if fretting_out_of_date(project_folder, track_id):
            self._set_notice(FRETTING_OLD_TEXT, again=False)
        elif tab_out_of_date(project_folder, track_id):
            self._set_notice(TAB_OLD_TEXT, again=True)
        else:
            self._set_notice(None, again=False)

    def _build(self) -> None:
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
        self._view = ScoreView(self.track.guid, tab=True).classes("w-full").style("height: calc(100vh - 160px)")

    def _set_notice(self, text: str | None, again: bool) -> None:
        """Show (with this text, with / without "Generate again") or hide the notice; the tab gives it room."""
        assert self._notice is not None and self._notice_text is not None and self._view is not None
        assert self._again_button is not None
        self._notice.set_visibility(text is not None)
        self._notice_text.set_text(text or "")
        self._again_button.set_visibility(again)
        self._view.style(f"height: calc(100vh - {NOTICE_HEIGHT_PX + 160 if text else 160}px)")

    async def _generate_again(self) -> None:
        """Generate the tab again with the settings it was last generated with (no dialog)."""
        project_folder = state.project_folder
        if project_folder is None or self._again_button is None or self._again_spinner is None:
            return
        button, spinner = self._again_button, self._again_spinner
        button.set_enabled(False)
        spinner.set_visibility(True)
        try:
            settings = load_tab_settings(project_folder, self.track.guid)
            await run.io_bound(generate_tab, project_folder, self.track.guid, settings)
        except Exception as e:  # no fretting / quantized notes any more, music21, ...
            ui.notify(f"Could not generate the tab: {e or type(e).__name__}", type="negative")
            return
        finally:
            button.set_enabled(True)
            spinner.set_visibility(False)
        ui.notify("Tab generated", type="positive")
        self.show()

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
                if which == "fretting":
                    ui.label("No fretting yet: the tab is written from it.")
                else:
                    ui.label('No tab yet: use "Generate tab…" in the track menu (top right).')
            if which == "fretting":
                ui.label('Use "Calculate fretting…" in the track menu (top right) first.').classes("text-sm")
