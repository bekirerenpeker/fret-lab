import dataclasses
from collections.abc import Callable

from nicegui import ui

from core.models.note import Instrument
from core.models.region import Region
from core.notes.cleanup import FILTERS, CleanupConfig
from core.notes.instruments import FAMILIES
from core.notes.note_models import NOTE_MODELS, NoteModel
from core.serialize import class_from_dict
from gui.pages.process.components.settings_form import settings_form
from gui.shared.busy import busy_label

CLEANUP_ITEM = "cleanup"  # key of the cleanup item in `expanded`
FAMILY_ITEM = "family"  # keys of the open instrument families in `expanded`: family/<name>


class NotesSidebar:
    """Collapsible panel on the right of the notes tab:
    - which note model made the notes (and its generation settings, read only);
    - the instruments found, by family, each switchable on / off (a family switches all of its own);
    - "Cleanup (whole track)": the cleanup filters, each with its settings;
    - one item per region (priority order, topmost first) with that region's settings for that model.

    on_region_change(region_guid, settings) / on_cleanup_change(filter_id, settings) are called with the
    full settings whenever one changes, and with {} when they are reset to the defaults.
    on_instruments_change(names, on) when instruments (one, or a whole family) are switched.
    """

    def __init__(
        self,
        on_region_change: Callable[[str, dict], object],
        on_cleanup_change: Callable[[str, dict], object],
        on_instruments_change: Callable[[list[str], bool], object],
    ) -> None:
        self.on_region_change = on_region_change
        self.updating = False  # the tab is bringing the notes up to date (a spinner in the header)
        self.on_cleanup_change = on_cleanup_change
        self.on_instruments_change = on_instruments_change
        self.instruments: list[Instrument] = []
        self.regions: list[Region] = []
        self.cleanup: CleanupConfig = {}
        self.model: NoteModel = next(iter(NOTE_MODELS.values()))
        self.generation: dict = {}  # the generation settings the notes were made with
        self.is_open = True
        self.expanded: set[str] = set()  # open items (kept when the list is rebuilt)
        self._render()

    def show(self, regions: list[Region], cleanup: CleanupConfig, model: NoteModel, generation: dict) -> None:
        """Rebuild with these settings (every time the tab is opened: they may have changed)."""
        self.regions = regions
        self.cleanup = cleanup
        self.model = model
        self.generation = generation
        self._render.refresh()

    def set_instruments(self, instruments: list[Instrument]) -> None:
        """The instruments of the notes just calculated."""
        if instruments != self.instruments:
            self.instruments = instruments
            self._instruments_item.refresh()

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
            with ui.column().classes("items-center gap-1"):
                ui.button(icon="chevron_left", on_click=self._toggle).props("flat round dense").tooltip(
                    "Show note settings"
                )
                ui.spinner(size="sm").bind_visibility_from(self, "updating")
            return
        with ui.column().classes("w-80 gap-2 shrink-0"):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label("Note settings").classes("text-lg font-bold")
                ui.space()
                busy_label().bind_visibility_from(self, "updating")
                ui.button(icon="chevron_right", on_click=self._toggle).props("flat round dense").tooltip(
                    "Hide note settings"
                )
            self._model_row()
            self._instruments_item()
            self._cleanup_item()
            ui.label(
                f"Per region, top region first ({self.model.name} settings). Regions are edited in the Audio tab."
            ).classes("text-xs text-muted mt-2")
            for region in self.regions:
                self._region_item(region)

    def _model_row(self) -> None:
        with ui.row().classes("w-full items-center no-wrap gap-2 text-sm"):
            ui.icon("memory", size="20px").classes("text-muted")
            ui.label("Notes from:").classes("text-muted")
            ui.label(self.model.name).classes("font-medium flex-1 ellipsis")
            ui.icon("info_outline", size="18px").classes("text-faint cursor-help").tooltip(
                f"{self.model.description} To use another model, run \"Calculate notes…\" from the track "
                "menu again. Each model keeps its own region settings."
            ).props("max-width=320px")
        if self.model.generation is not None:
            values = class_from_dict(self.model.generation, self.generation)
            with ui.column().classes("w-full gap-0 pl-7 text-xs text-muted"):
                for f in dataclasses.fields(self.model.generation):
                    label = f.metadata.get("ui", {}).get("label", f.name)
                    value = getattr(values, f.name)
                    if isinstance(value, bool):
                        value = "on" if value else "off"
                    ui.label(f"{label}: {value}")

    @ui.refreshable_method
    def _instruments_item(self) -> None:
        if not self.instruments:
            return
        single = len(self.instruments) == 1  # drawn in the usual note colour
        with ui.card().props("flat bordered").classes("w-full px-2 py-1 gap-0"):
            with ui.row().classes("w-full items-center no-wrap gap-2 py-1"):
                ui.icon("queue_music", size="20px").classes("text-muted")
                ui.label("Instruments").classes("flex-1")
                ui.icon("info_outline", size="18px").classes("text-faint cursor-help").tooltip(
                    "The instruments the model found. Switched-off ones are left out of the notes, so the "
                    "next steps (Quantized, Sheet Music, Fretting, Tab) work as if they weren't there."
                ).props("max-width=320px")
            for family in FAMILIES:
                members = [i for i in self.instruments if i.family == family]
                if members:
                    self._family_rows(family, members, single)

    def _family_rows(self, family: str, members: list[Instrument], single: bool) -> None:
        key = f"{FAMILY_ITEM}/{family}"
        is_open = key in self.expanded
        names = [i.name for i in members]
        on = [i.on for i in members]
        state = True if all(on) else False if not any(on) else None  # None: half checked

        def fold() -> None:
            self.expanded.symmetric_difference_update({key})
            self._instruments_item.refresh()

        with ui.row().classes("w-full items-center no-wrap gap-0"):
            ui.button(icon="expand_more" if is_open else "chevron_right", on_click=fold).props(
                "flat round dense size=sm"
            )
            ui.checkbox(value=state, on_change=lambda e: self.on_instruments_change(names, bool(e.value))).props(
                "dense"
            )
            ui.label(family).classes("flex-1 ellipsis ml-2" + ("" if any(on) else " text-faint"))
            ui.label(str(sum(i.count for i in members))).classes("text-xs text-muted")
        if not is_open:
            return
        for instrument in members:
            with ui.row().classes("w-full items-center no-wrap gap-2 pl-8"):
                ui.checkbox(
                    value=instrument.on,
                    on_change=lambda e, name=instrument.name: self.on_instruments_change([name], bool(e.value)),
                ).props("dense")
                color = "var(--q-primary)" if single else instrument.color
                ui.element("div").classes("rounded-sm shrink-0").style(
                    f"width: 12px; height: 12px; background: {color}"
                )
                ui.label(instrument.name).classes("flex-1 ellipsis" + ("" if instrument.on else " text-faint"))
                ui.label(str(instrument.count)).classes("text-xs text-muted")

    def _cleanup_item(self) -> None:
        with ui.card().props("flat bordered").classes("w-full p-0"), self._expansion(CLEANUP_ITEM) as item:
            with item.add_slot("header"), ui.row().classes("w-full items-center no-wrap gap-2"):
                ui.icon("cleaning_services", size="20px").classes("text-muted")
                ui.label("Cleanup (whole track)").classes("flex-1")
            ui.label("Runs after the regions are merged, top to bottom.").classes("text-xs text-muted px-1")
            for cleanup_filter in FILTERS:
                saved = self.cleanup.get(cleanup_filter.id, {})
                with self._expansion(f"{CLEANUP_ITEM}/{cleanup_filter.id}") as sub:
                    with sub.add_slot("header"), ui.row().classes("w-full items-center no-wrap gap-2"):
                        ui.label(cleanup_filter.name).classes("flex-1")
                        on_badge = ui.badge("on").props("color=primary")
                        on_badge.set_visibility(bool(saved.get("enabled")))
                    ui.label(cleanup_filter.description).classes("text-sm text-soft px-1")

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
                    " border: 1px solid var(--q-swatch-border)"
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
