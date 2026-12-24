import dataclasses
from collections.abc import Callable

from nicegui import ui

from core.models.region import Region
from core.quantize.marks import HARMONICS, HIDDEN
from core.quantize.parts import SPLITTERS, PartsSetup
from core.quantize.strokes import STROKE_CHOICES
from core.quantize.settings import QUANTIZE_SETTINGS_KEY, QuantizeSettings
from gui import settings
from gui.pages.process.components.settings_form import settings_form
from gui.shared.busy import busy_label


class QuantizedSidebar:
    """Collapsible panel on the right of the quantized tab: the Parts card (how the notes are split into parts,
    which parts are on), then one item per region (priority order, topmost first) with that region's quantize
    settings.

    on_region_change(region_guid, settings) is called with the full settings whenever one changes,
    and with {} when they are reset to the defaults. on_parts_change(setup) with the whole parts setup
    whenever any of it changes. on_marks_change(kind, enabled) when harmonics / hiding (HARMONICS / HIDDEN) are
    switched on / off.
    """

    def __init__(
        self,
        on_region_change: Callable[[str, dict], object],
        on_parts_change: Callable[[PartsSetup], object],
        on_marks_change: Callable[[str, bool], object],
    ) -> None:
        self.on_region_change = on_region_change
        self.updating = False  # the tab is bringing the notes up to date (a spinner in the header)
        self.on_parts_change = on_parts_change
        self.on_marks_change = on_marks_change
        self.enabled = {HARMONICS: True, HIDDEN: True}  # the switches
        self.counts = {HARMONICS: 0, HIDDEN: 0}  # notes marked as harmonics / hidden (of the parts shown)
        self.regions: list[Region] = []
        self.setup = PartsSetup()
        self.parts: list[dict] = []  # parts_summary of the last quantizing
        self.is_open = True
        self.expanded: set[str] = set()  # open items (kept when the list is rebuilt)
        self._render()

    def show(self, regions: list[Region], setup: PartsSetup, harmonics_enabled: bool, hidden_enabled: bool) -> None:
        """Rebuild with these regions, parts setup and harmonics / hiding switches (every time the tab is opened:
        they may have changed)."""
        self.regions = regions
        self.setup = setup
        self.enabled = {HARMONICS: harmonics_enabled, HIDDEN: hidden_enabled}
        self._render.refresh()

    def set_mark_counts(self, harmonics: int, hidden: int) -> None:
        """How many notes are marked as harmonics / hidden (after each quantizing)."""
        self.counts = {HARMONICS: harmonics, HIDDEN: hidden}
        self._mark_rows.refresh()

    def _marks_switched(self, kind: str, enabled: bool) -> object:
        self.enabled[kind] = enabled
        return self.on_marks_change(kind, enabled)

    def set_parts(self, parts: list[dict]) -> None:
        """The parts of the last quantizing (parts_summary): their rows."""
        self.parts = parts
        self._part_rows.refresh()

    def _changed(self, **changes) -> None:
        self.setup = dataclasses.replace(self.setup, **changes)
        return self.on_parts_change(self.setup)

    def _splitter_changed(self, key: str) -> object:
        if key == self.setup.splitter:
            return None
        result = self._changed(splitter=key, settings={})
        self._splitter_settings.refresh()
        return result

    def _switch(self, part_id: str, on: bool) -> object:
        off = [i for i in self.setup.off if i != part_id] + ([] if on else [part_id])
        return self._changed(off=off)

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
                    "Show quantize settings"
                )
                ui.spinner(size="sm").bind_visibility_from(self, "updating")
            return
        with ui.column().classes("w-80 gap-2 shrink-0"):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label("Quantize settings").classes("text-lg font-bold")
                ui.space()
                busy_label().bind_visibility_from(self, "updating")
                ui.button(icon="chevron_right", on_click=self._toggle).props("flat round dense").tooltip(
                    "Hide quantize settings"
                )
            ui.label(
                "Per region, top region first. A note uses the region it starts in. "
                "Regions are edited in the Audio tab."
            ).classes("text-xs text-muted")
            self._parts_card()
            self._marks_card()
            for region in self.regions:
                self._region_item(region)

    def _parts_card(self) -> None:
        with ui.card().props("flat bordered").classes("w-full gap-1 p-2"):
            ui.label("Parts").classes("font-bold")
            ui.label(
                "Splits the notes into parts (like separate guitars): each is written, fretted and tabbed on "
                "its own. Switched-off parts are left out of the next steps."
            ).classes("text-xs text-muted")
            ui.select(
                {key: s.name for key, s in SPLITTERS.items()},
                label="Split",
                value=self.setup.splitter,
                on_change=lambda e: self._splitter_changed(e.value),
            ).props("dense").classes("w-full")
            self._splitter_settings()
            self._part_rows()
            ui.select(
                STROKE_CHOICES,
                label="Stroke directions",
                value=self.setup.strokes,
                on_change=lambda e: self._changed(strokes=e.value) if e.value != self.setup.strokes else None,
            ).props("dense").classes("w-full").tooltip(
                "Down / up arrows on the strums (3+ notes together), also written into the sheet music and tab. "
                "Pendulum: down on the main pulse of the strumming, up in between. From audio: measured in the "
                "audio (which strings sound first), checked against the bars around; where it can't tell, "
                "the pendulum. Faint arrows: from the pendulum."
            )

    @ui.refreshable_method
    def _splitter_settings(self) -> None:
        settings_form(
            SPLITTERS[self.setup.splitter].settings,
            self.setup.settings,
            lambda values: self._changed(settings=values),
            compact=True,
            on_reset=lambda: self._changed(settings={}),
        )

    @ui.refreshable_method
    def _part_rows(self) -> None:
        if len(self.parts) < 2:
            return
        for part in self.parts:
            with ui.row().classes("w-full items-center no-wrap gap-2"):
                ui.element("div").classes("rounded shrink-0").style(
                    f"width: 14px; height: 14px; background: {part['color']}; border: 1px solid var(--q-swatch-border)"
                )
                ui.label(part["name"]).classes("flex-1 ellipsis")
                ui.label(f"{part['count']} notes").classes("text-xs text-muted")
                ui.switch(
                    value=part["enabled"], on_change=lambda e, i=part["id"]: self._switch(i, e.value)
                ).props("dense")

    def _marks_card(self) -> None:
        with ui.card().props("flat bordered").classes("w-full gap-1 p-2"):
            self._mark_rows()
            ui.label(
                f"Hold {settings.harmonic_shortcut()} and move over notes to mark them as played as natural "
                f"harmonics, {settings.hide_shortcut()} to hide them (keys: Settings); with "
                "Shift held as well, the marks are taken off. Harmonics on: the fretting plays marked notes as "
                "harmonics (Calculate fretting… picks the allowed nodes). Hiding on: hidden notes are silent and "
                "left out of the sheet music, fretting and tab. Off: the notes are used as normal; the marks are "
                "kept."
            ).classes("text-xs text-muted")

    @ui.refreshable_method
    def _mark_rows(self) -> None:
        rows = [
            (HARMONICS, "Harmonics", "background: var(--q-primary); border: 2px solid var(--q-harmonic-edge); box-shadow: 0 0 0 1px var(--q-harmonic-rim)"),
            (HIDDEN, "Hidden notes", "background: var(--q-primary); opacity: 0.3"),
        ]
        for kind, name, swatch in rows:
            with ui.row().classes("w-full items-center no-wrap gap-2"):
                ui.element("div").classes("rounded shrink-0").style(f"width: 14px; height: 14px; {swatch}")
                ui.label(name).classes("flex-1 font-bold ellipsis")
                ui.label(f"{self.counts[kind]} notes").classes("text-xs text-muted")
                ui.switch(
                    value=self.enabled[kind], on_change=lambda e, k=kind: self._marks_switched(k, e.value)
                ).props("dense")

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
                    QuantizeSettings,
                    region.settings.get(QUANTIZE_SETTINGS_KEY, {}),
                    lambda values: self.on_region_change(region.guid, values),
                    compact=True,
                    on_reset=lambda: self.on_region_change(region.guid, {}),
                )
