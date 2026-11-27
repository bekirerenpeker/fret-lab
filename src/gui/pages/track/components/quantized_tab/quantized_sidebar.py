from collections.abc import Callable

from nicegui import ui

from core.models.region import Region
from core.quantize.settings import QUANTIZE_SETTINGS_KEY, QuantizeSettings
from gui.pages.process.components.settings_form import settings_form


class QuantizedSidebar:
    """Collapsible panel on the right of the quantized tab: one item per region (priority order, topmost
    first) with that region's quantize settings.

    on_region_change(region_guid, settings) is called with the full settings whenever one changes,
    and with {} when they are reset to the defaults.
    """

    def __init__(self, on_region_change: Callable[[str, dict], object]) -> None:
        self.on_region_change = on_region_change
        self.regions: list[Region] = []
        self.is_open = True
        self.expanded: set[str] = set()  # open items (kept when the list is rebuilt)
        self._render()

    def show(self, regions: list[Region]) -> None:
        """Rebuild with these regions (every time the tab is opened: they may have changed)."""
        self.regions = regions
        self._render.refresh()

    def _toggle(self) -> None:
        self.is_open = not self.is_open
        self._render.refresh()

    def _expansion(self, key: str) -> ui.expansion:
        """An expandable item that remembers whether it was open."""

        def changed(open_: bool) -> None:
            if open_:
                self.expanded.add(key)
            else:
                self.expanded.discard(key)

        return ui.expansion(value=key in self.expanded, on_value_change=lambda e: changed(e.value)).classes(
            "w-full"
        )

    @ui.refreshable_method
    def _render(self) -> None:
        if not self.is_open:
            ui.button(icon="chevron_left", on_click=self._toggle).props("flat round dense").tooltip(
                "Show quantize settings"
            )
            return
        with ui.column().classes("w-80 gap-2 shrink-0"):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label("Quantize settings").classes("text-lg font-bold")
                ui.space()
                ui.button(icon="chevron_right", on_click=self._toggle).props("flat round dense").tooltip(
                    "Hide quantize settings"
                )
            ui.label(
                "Per region, top region first. A note uses the region it starts in. "
                "Regions are edited in the Audio tab."
            ).classes("text-xs text-grey-7")
            for region in self.regions:
                self._region_item(region)

    def _region_item(self, region: Region) -> None:
        with ui.card().props("flat bordered").classes("w-full p-0"), self._expansion(region.guid) as item:
            with item.add_slot("header"), ui.row().classes("w-full items-center no-wrap gap-2"):
                ui.element("div").classes("rounded shrink-0").style(
                    f"width: 20px; height: 20px; background: {region.color};"
                    " border: 1px solid rgba(0, 0, 0, 0.2)"
                )
                ui.label(region.name).classes("flex-1 ellipsis")
            with ui.column().classes("w-full gap-1 px-1"):
                settings_form(
                    QuantizeSettings,
                    region.settings.get(QUANTIZE_SETTINGS_KEY, {}),
                    lambda values: self.on_region_change(region.guid, values),
                    compact=True,
                    on_reset=lambda: self.on_region_change(region.guid, {}),
                )
