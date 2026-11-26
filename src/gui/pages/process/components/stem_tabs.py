from collections.abc import Callable

from nicegui import ui

from core.processing.models import MIX_STEM, PER_STEM, ChainConfig, SlotConfig
from core.processing.registry import SLOTS, SLOTS_BY_ID
from gui.pages.process.components.preview_row import PreviewContext
from gui.pages.process.components.step_card import StepCard


def _stems(config: ChainConfig) -> list[str]:
    """The kept stems of the chosen separator, or just "mix" when separation is off."""
    slot_config = config.slots.get("separation", SlotConfig())
    step = SLOTS_BY_ID["separation"].option(slot_config.choice)
    if not slot_config.enabled or step is None:
        return [MIX_STEM]
    return [s for s in step.outputs if s not in slot_config.discarded]


class StemTabs(ui.column):
    """One tab per stem, each with the per-stem cards. Settings are kept per stem name."""

    def __init__(
        self,
        config: ChainConfig,
        on_change: Callable[[], None],
        preview_for: Callable[[str], PreviewContext],  # stem -> what its cards need for previews
    ) -> None:
        super().__init__()
        self.classes("w-full gap-0")
        self.config = config
        self.on_change = on_change
        self.preview_for = preview_for
        self.stems = _stems(config)
        self.selected = self.stems[0]
        with self:
            self._render()

    def update_stems(self) -> None:
        """Call after the separation card changed: rebuilds only if the stems changed."""
        stems = _stems(self.config)
        if stems != self.stems:
            self.stems = stems
            self._render.refresh()

    def _select(self, stem: str) -> None:
        self.selected = stem

    @ui.refreshable_method
    def _render(self) -> None:
        if self.selected not in self.stems:
            self.selected = self.stems[0]
        with ui.tabs(value=self.selected, on_change=lambda e: self._select(e.value)).classes("w-full") as tabs:
            for stem in self.stems:
                ui.tab(stem, label=stem.replace("_", " ").capitalize())
        with ui.tab_panels(tabs, value=self.selected).classes("w-full"):
            for stem in self.stems:
                stem_configs = self.config.stems.setdefault(stem, {})
                with ui.tab_panel(stem).classes("gap-4 px-0"):
                    for slot in SLOTS:
                        if slot.section == PER_STEM:
                            StepCard(
                                slot,
                                stem_configs.setdefault(slot.id, SlotConfig()),
                                self.on_change,
                                self.preview_for(stem),
                            )
