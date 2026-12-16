from collections.abc import Callable

from nicegui import ui

from core.fretting.settings import FRETTING_SETTINGS_KEY, FrettingPreferences, FrettingSetup
from core.fretting.tunings import BASS_STRING_COUNTS
from core.models.region import Region
from gui.pages.process.components.settings_form import settings_form


class FrettingSidebar:
    """Collapsible panel on the right of the fretting tab: the setup the fretting was calculated with (read
    only), then one item per region (priority order, topmost first) with that region's fretting preferences.

    on_region_change(region_guid, settings) is called with the full preferences whenever one changes, and
    with {} when they are reset to the defaults. Changes don't recalculate (the tab says it is out of date).
    """

    def __init__(self, on_region_change: Callable[[str, dict], object]) -> None:
        self.on_region_change = on_region_change
        self.regions: list[Region] = []
        self.setup: FrettingSetup | None = None
        self.fit_counts: tuple[int, int] | None = None  # (moved, octave doubles dropped) when fitting the range
        self.harmonics = (0, 0)  # notes placed as (natural, fretted) harmonics
        self.is_open = True
        self.expanded: set[str] = set()  # open items (kept when the list is rebuilt)
        self._render()

    def show(
        self,
        regions: list[Region],
        setup: FrettingSetup,
        fit_counts: tuple[int, int] | None = None,
        harmonics: tuple[int, int] = (0, 0),
    ) -> None:
        """Rebuild with these regions and setup (every time the tab is opened: they may have changed)."""
        self.regions = regions
        self.setup = setup
        self.fit_counts = fit_counts
        self.harmonics = harmonics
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
                "Show fretting preferences"
            )
            return
        with ui.column().classes("w-80 gap-2 shrink-0"):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label("Fretting").classes("text-lg font-bold")
                ui.space()
                ui.button(icon="chevron_right", on_click=self._toggle).props("flat round dense").tooltip(
                    "Hide fretting preferences"
                )
            if self.setup is not None:
                self._setup_card(self.setup)
            ui.label(
                "Preferences per region, top region first. Notes played together use the region of the first "
                'one. Changes are used the next time it is calculated ("Calculate again" above). Regions are '
                "edited in the Audio tab."
            ).classes("text-xs text-muted")
            for region in self.regions:
                self._region_item(region)

    def _setup_card(self, setup: FrettingSetup) -> None:
        kind = "bass" if setup.strings in BASS_STRING_COUNTS else "guitar"
        with ui.card().props("flat bordered").classes("w-full gap-1 p-3"):
            ui.label("Calculated for").classes("text-sm font-bold")
            ui.label(f"{setup.strings}-string {kind}, {setup.preset}: {' '.join(setup.tuning)}").classes("text-sm")
            capo = f"capo at fret {setup.capo}" if setup.capo else "no capo"
            ui.label(f"{capo}, frets up to {setup.max_fret}").classes("text-sm")
            if setup.transpose:
                ui.label(f"transposed {setup.transpose:+d} semitones").classes("text-sm")
            if setup.fit_range:
                text = "fitted into the range"
                if self.fit_counts is not None:
                    moved, merged = self.fit_counts
                    text += f": {moved} notes moved by octaves" + (f", {merged} octave doubles dropped" if merged else "")
                ui.label(text).classes("text-sm")
            if self.harmonics[0]:
                nodes = " ".join(f"<{n}>" for n in sorted(setup.harmonic_nodes))
                ui.label(f"natural harmonics ({nodes}): {self.harmonics[0]} placed").classes("text-sm")
            if setup.fretted_harmonics:
                ui.label(f"fretted harmonics: {self.harmonics[1]} placed").classes("text-sm")
            ui.label('Change it with "Calculate fretting…" in the track menu.').classes("text-xs text-muted")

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
                    FrettingPreferences,
                    region.settings.get(FRETTING_SETTINGS_KEY, {}),
                    lambda values: self.on_region_change(region.guid, values),
                    compact=True,
                    on_reset=lambda: self.on_region_change(region.guid, {}),
                )
