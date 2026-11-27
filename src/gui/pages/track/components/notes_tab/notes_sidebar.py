from collections.abc import Callable

from nicegui import ui

from core.models.region import Region
from core.notes.cleanup import FILTERS, CleanupConfig
from core.notes.note_models import NOTE_MODELS, NoteModel
from gui.pages.process.components.settings_form import settings_form

CLEANUP_ITEM = "cleanup"  # key of the cleanup item in `expanded`


class NotesSidebar:
    """Collapsible panel on the right of the notes tab:
    - which note model made the notes;
    - "Cleanup (whole track)": the cleanup filters, each with its settings;
    - one item per region (priority order, topmost first) with that region's settings for that model.

    on_region_change(region_guid, settings) / on_cleanup_change(filter_id, settings) are called with the
    full settings whenever one changes, and with {} when they are reset to the defaults.
    """

    def __init__(
        self,
        on_region_change: Callable[[str, dict], object],
        on_cleanup_change: Callable[[str, dict], object],
    ) -> None:
        self.on_region_change = on_region_change
        self.on_cleanup_change = on_cleanup_change
        self.regions: list[Region] = []
        self.cleanup: CleanupConfig = {}
        self.model: NoteModel = next(iter(NOTE_MODELS.values()))
        self.is_open = True
        self.expanded: set[str] = set()  # open items (kept when the list is rebuilt)
        self._render()

    def show(self, regions: list[Region], cleanup: CleanupConfig, model: NoteModel) -> None:
        """Rebuild with these settings (every time the tab is opened: they may have changed)."""
        self.regions = regions
        self.cleanup = cleanup
        self.model = model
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
            self._model_row()
            self._cleanup_item()
            ui.label(
                f"Per region, top region first ({self.model.name} settings). Regions are edited in the Audio tab."
            ).classes("text-xs text-grey-7 mt-2")
            for region in self.regions:
                self._region_item(region)

    def _model_row(self) -> None:
        with ui.row().classes("w-full items-center no-wrap gap-2 text-sm"):
            ui.icon("memory", size="20px").classes("text-grey-7")
            ui.label("Notes from:").classes("text-grey-7")
            ui.label(self.model.name).classes("font-medium flex-1 ellipsis")
            ui.icon("info_outline", size="18px").classes("text-grey-6 cursor-help").tooltip(
                f"{self.model.description} To use another model, run \"Calculate notes…\" from the track "
                "menu again. Each model keeps its own region settings."
            ).props("max-width=320px")

    def _cleanup_item(self) -> None:
        with ui.card().props("flat bordered").classes("w-full p-0"), self._expansion(CLEANUP_ITEM) as item:
            with item.add_slot("header"), ui.row().classes("w-full items-center no-wrap gap-2"):
                ui.icon("cleaning_services", size="20px").classes("text-grey-7")
                ui.label("Cleanup (whole track)").classes("flex-1")
            ui.label("Runs after the regions are merged, top to bottom.").classes("text-xs text-grey-7 px-1")
            for cleanup_filter in FILTERS:
                saved = self.cleanup.get(cleanup_filter.id, {})
                with self._expansion(f"{CLEANUP_ITEM}/{cleanup_filter.id}") as sub:
                    with sub.add_slot("header"), ui.row().classes("w-full items-center no-wrap gap-2"):
                        ui.label(cleanup_filter.name).classes("flex-1")
                        on_badge = ui.badge("on").props("color=primary")
                        on_badge.set_visibility(bool(saved.get("enabled")))
                    ui.label(cleanup_filter.description).classes("text-sm text-grey-8 px-1")

                    def changed(values: dict, filter_id: str = cleanup_filter.id, badge: ui.badge = on_badge) -> object:
                        badge.set_visibility(bool(values.get("enabled")))
                        return self.on_cleanup_change(filter_id, values)

                    with ui.column().classes("w-full gap-1 px-1"):
                        settings_form(
                            cleanup_filter.settings,
                            saved,
                            changed,
                            compact=True,
                            on_reset=lambda changed=changed: changed({}),
                        )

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
                    self.model.settings,
                    region.settings.get(self.model.settings_key, {}),
                    lambda values: self.on_region_change(region.guid, values),
                    compact=True,
                    on_reset=lambda: self.on_region_change(region.guid, {}),
                )
