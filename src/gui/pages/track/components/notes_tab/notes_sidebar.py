from collections.abc import Callable

from nicegui import ui

from core.models.region import Region
from core.notes.settings import NOTES_SETTINGS_KEY, NoteSettings
from gui.pages.process.components.settings_form import settings_form


class NotesSidebar:
    """Collapsible list on the right of the notes tab: one expandable item per region
    (priority order, topmost first) holding that region's note settings.

    on_change(region_guid, settings) is called with the region's full notes settings
    whenever one of them changes (sliders: when released).
    """

    def __init__(self, on_change: Callable[[str, dict], object]) -> None:
        self.on_change = on_change
        self.regions: list[Region] = []
        self.is_open = True
        self.expanded: set[str] = set()  # guids of the open items (kept when the list is rebuilt)
        self._render()

    def set_regions(self, regions: list[Region]) -> None:
        """Show these regions (rebuilt every time the tab is opened: they may have changed)."""
        self.regions = regions
        self._render.refresh()

    def _toggle(self) -> None:
        self.is_open = not self.is_open
        self._render.refresh()

    def _set_expanded(self, guid: str, value: bool) -> None:
        if value:
            self.expanded.add(guid)
        else:
            self.expanded.discard(guid)

    @ui.refreshable_method
    def _render(self) -> None:
        if not self.is_open:
            ui.button(icon="chevron_left", on_click=self._toggle).props("flat round dense").tooltip(
                "Show note settings"
            )
            return
        with ui.column().classes("w-80 gap-2 shrink-0"):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label("Note settings").classes("text-lg font-bold")
                ui.space()
                ui.button(icon="chevron_right", on_click=self._toggle).props("flat round dense").tooltip(
                    "Hide note settings"
                )
            ui.label("Per region, top region first. Regions are edited in the Audio tab.").classes(
                "text-xs text-grey-7"
            )
            for region in self.regions:
                self._region_item(region)

    def _region_item(self, region: Region) -> None:
        with (
            ui.card().props("flat bordered").classes("w-full p-0"),
            ui.expansion(
                value=region.guid in self.expanded,
                on_value_change=lambda e: self._set_expanded(region.guid, e.value),
            ).classes("w-full") as item,
        ):
            with item.add_slot("header"), ui.row().classes("w-full items-center no-wrap gap-2"):
                ui.element("div").classes("rounded shrink-0").style(
                    f"width: 20px; height: 20px; background: {region.color};"
                    " border: 1px solid rgba(0, 0, 0, 0.2)"
                )
                ui.label(region.name).classes("flex-1 ellipsis")
            with ui.column().classes("w-full gap-1 px-1"):
                settings_form(
                    NoteSettings,
                    region.settings.get(NOTES_SETTINGS_KEY, {}),
                    lambda values: self.on_change(region.guid, values),
                    compact=True,
                )
