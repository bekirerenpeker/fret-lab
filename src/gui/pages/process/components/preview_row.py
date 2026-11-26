import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from nicegui import ui

from core.processing.models import ChainConfig
from gui import jobs, previews


class PreviewPlayer:
    """Plays one preview at a time in the browser; starting one stops the other."""

    def __init__(self) -> None:
        self.current: ui.button | None = None
        ui.on("preview_ended", lambda: self._reset())

    def toggle(self, button: ui.button, url: str) -> None:
        if self.current is button:
            ui.run_javascript("window.fretPreview?.pause()")
            self._reset()
            return
        self._reset()
        ui.run_javascript(
            "const a = window.fretPreview ??= new Audio();"
            "a.onended = () => emitEvent('preview_ended');"
            f"a.src = {json.dumps(url)}; a.currentTime = 0; a.play();"
        )
        button.props("icon=stop")
        self.current = button

    def _reset(self) -> None:
        if self.current is not None and not self.current.is_deleted:
            self.current.props("icon=play_arrow")
        self.current = None


@dataclass
class PreviewContext:
    """What a card needs to calculate its preview."""

    project_folder: str
    track_id: str
    config: ChainConfig
    stem: str | None  # the card's stem tab, None before / at separation
    get_time: Callable[[], Awaitable[float]]  # the player's playhead
    player: PreviewPlayer


class PreviewRow(ui.row):
    """Calculate preview button + one play button per output (tooltip: its labels)."""

    def __init__(self, slot_id: str, context: PreviewContext, enabled: bool) -> None:
        super().__init__()
        self.classes("w-full items-center gap-1")
        self.slot_id = slot_id
        self.context = context
        self.key = (context.track_id, slot_id, context.stem)
        with self:
            self.button = ui.button("Calculate preview", icon="hearing", on_click=self._calculate).props(
                "flat dense no-caps"
            )
            if not enabled or jobs.running_job():
                self.button.disable()
            self._outputs()

    async def _calculate(self) -> None:
        self.button.props("loading")
        try:
            center = await self.context.get_time()
            await previews.calculate(
                self.context.project_folder,
                self.context.track_id,
                self.context.config,
                self.slot_id,
                self.context.stem,
                center,
            )
        except Exception as e:
            ui.notify(f"Preview failed: {e}", type="negative", multi_line=True)
        finally:
            self.button.props(remove="loading")
        self._outputs.refresh()

    @ui.refreshable_method
    def _outputs(self) -> None:
        for labels, url in previews.results.get(self.key, []):
            button = ui.button(icon="play_arrow").props("flat round dense")
            button.on_click(lambda button=button, url=url: self.context.player.toggle(button, url))
            button.tooltip(labels)
