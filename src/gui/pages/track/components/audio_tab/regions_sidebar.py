from collections.abc import Awaitable, Callable

from nicegui import ui

from core.actions.region import create_new_region, get_regions, save_regions
from core.models.region import Region
from core.models.track import Track
from gui import state
from gui.shared.confirm_dialog import confirm_delete

# Convention: the last region is the base region (whole track, lowest priority).
# The sidebar enforces it: no drag handle, no delete, start/end locked, nothing below it.

_INVALID_CARD_CLASSES = "bg-error-bg"  # card tint when start > end


def _format_time(seconds: float) -> str:
    """83.5 -> "1:23.500" (minutes:seconds.milliseconds)."""
    total = round(seconds, 3)  # round first, so 59.9999 becomes 1:00.000 and not 0:60.000
    minutes = int(total // 60)
    return f"{minutes}:{total - minutes * 60:06.3f}"


def _parse_time(text: str) -> float | None:
    """"1:23.5" -> 83.5, "83.5" (plain seconds) -> 83.5, anything else -> None."""
    text = text.strip()
    try:
        if ":" in text:
            minutes, seconds = text.split(":", 1)
            return int(minutes or 0) * 60 + float(seconds or 0)
        return float(text)
    except ValueError:
        return None


class RegionsSidebar:
    """Collapsible regions list on the right side of the audio tab.

    Every change is saved to regions.json right away, then on_change(regions)
    is called (the audio tab passes AudioView.set_regions so the overlay redraws).
    """

    def __init__(
        self,
        track: Track,
        regions: list[Region],
        on_change: Callable[[list[Region]], object],
        get_time: Callable[[], Awaitable[float]],
    ) -> None:
        assert state.project_folder is not None
        self.project_folder = state.project_folder
        self.track = track
        self.regions = regions  # topmost first
        self.on_change = on_change
        self.get_time = get_time  # current playhead time (AudioView.get_time)
        self.is_open = True
        self._dragged: Region | None = None
        self._render()

    # ---------- saving ----------

    def _save(self) -> None:
        # settings of other systems (e.g. note settings, edited in the notes tab) may be newer
        # on disk than in this list: take them from there, so saving here never undoes them
        on_disk = {r.guid: r.settings for r in get_regions(self.track, self.project_folder)}
        for region in self.regions:
            region.settings = on_disk.get(region.guid, region.settings)
        save_regions(self.track, self.project_folder, self.regions)
        self.on_change(self.regions)

    # ---------- actions ----------

    def _toggle(self) -> None:
        self.is_open = not self.is_open
        self._render.refresh()

    def _add(self) -> None:
        create_new_region(self.track, self.project_folder)  # adds it on top + saves
        self.regions = get_regions(self.track, self.project_folder)
        self.on_change(self.regions)
        self._render.refresh()

    async def _delete(self, region: Region) -> None:
        if not await confirm_delete(region.name):
            return
        self.regions.remove(region)
        self._save()
        self._render.refresh()

    def _drop_on(self, target: Region) -> None:
        """Move the dragged region to the target's place in the list."""
        dragged, self._dragged = self._dragged, None
        if dragged is None or dragged is target:
            return
        target_index = self.regions.index(target)
        self.regions.remove(dragged)
        # never below the base region (the last one)
        self.regions.insert(min(target_index, len(self.regions) - 1), dragged)
        self._save()
        self._render.refresh()

    def _set_name(self, region: Region, name: str) -> None:
        region.name = name
        self._save()

    def _set_color(
        self, region: Region, swatch: ui.element, picker: ui.color_picker, color: str
    ) -> None:
        region.color = color
        swatch.style(f"background: {color}")
        picker.set_color(color)  # so the picker shows this color when reopened
        self._save()

    def _commit_time(
        self, region: Region, card: ui.card, field: ui.input, is_start: bool
    ) -> None:
        """When a time field is done being edited: parse, clamp to the track, save."""
        value = _parse_time(field.value)
        if value is None:  # not a time: put the old value back
            current = region.start_sec if is_start else region.end_sec
            field.value = _format_time(current)
            return
        self._apply_time(region, card, field, is_start, value)

    async def _set_to_playhead(
        self, region: Region, card: ui.card, field: ui.input, is_start: bool
    ) -> None:
        self._apply_time(region, card, field, is_start, await self.get_time())

    def _apply_time(
        self, region: Region, card: ui.card, field: ui.input, is_start: bool, value: float
    ) -> None:
        """Clamp to the track, show it in the field, save if it changed."""
        current = region.start_sec if is_start else region.end_sec
        value = min(max(value, 0.0), self.track.audio.duration_sec)
        field.value = _format_time(value)  # show the clamped, cleaned-up value
        if value == current:
            return
        if is_start:
            region.start_sec = value
        else:
            region.end_sec = value
        self._mark_invalid(card, region)
        self._save()

    @staticmethod
    def _mark_invalid(card: ui.card, region: Region) -> None:
        if region.start_sec > region.end_sec:
            card.classes(add=_INVALID_CARD_CLASSES)
        else:
            card.classes(remove=_INVALID_CARD_CLASSES)

    # ---------- drawing ----------

    @ui.refreshable_method
    def _render(self) -> None:
        if not self.is_open:
            ui.button(icon="chevron_left", on_click=self._toggle).props(
                "flat round dense"
            ).tooltip("Show regions")
            return
        with ui.column().classes("w-80 gap-2 shrink-0"):
            with ui.row().classes("w-full items-center no-wrap"):
                ui.label("Regions").classes("text-lg font-bold")
                ui.space()
                ui.button(icon="add", on_click=self._add).props(
                    "flat round dense"
                ).tooltip("New region")
                ui.button(icon="chevron_right", on_click=self._toggle).props(
                    "flat round dense"
                ).tooltip("Hide regions")
            for index, region in enumerate(self.regions):
                self._region_card(region, is_base=index == len(self.regions) - 1)

    def _region_card(self, region: Region, is_base: bool) -> None:
        card = ui.card().props("flat bordered").classes("w-full p-2 gap-1")
        self._mark_invalid(card, region)
        # dropping a dragged region on this card moves it here
        card.on("dragover.prevent", js_handler="() => {}")  # allow dropping (browser-only)
        card.on("drop", lambda: self._drop_on(region))
        with card:
            with ui.row().classes("w-full items-center no-wrap gap-1"):
                if is_base:
                    ui.icon("lock").classes("text-subtle").tooltip("Base region")
                else:
                    ui.icon("drag_indicator").classes("text-subtle cursor-grab").props(
                        "draggable"
                    ).on("dragstart", lambda: setattr(self, "_dragged", region))

                # clicking the swatch opens the picker; a color is applied on release.
                # The picker hangs on an outer box that never changes: if it were inside
                # the swatch, recoloring the swatch would redraw (and close) the picker.
                with ui.element("div").classes("cursor-pointer shrink-0"):
                    swatch = ui.element("div").classes("rounded").style(
                        f"width: 24px; height: 24px; background: {region.color};"
                        " border: 1px solid var(--q-swatch-border)"
                    )
                    picker = ui.color_picker(
                        on_pick=lambda e: self._set_color(region, swatch, picker, e.color)
                    ).set_color(region.color)

                ui.input(
                    value=region.name,
                    on_change=lambda e: self._set_name(region, e.value),
                ).props("dense borderless").classes("flex-1")

                if not is_base:
                    ui.button(
                        icon="delete", on_click=lambda: self._delete(region)
                    ).props("flat round dense").tooltip("Delete region")

            self._time_field("Start", region, card, is_start=True, locked=is_base)
            self._time_field("End", region, card, is_start=False, locked=is_base)

    def _time_field(
        self, label: str, region: Region, card: ui.card, is_start: bool, locked: bool
    ) -> None:
        """A m:ss.sss text field (applied on Enter or leaving it) + a set-to-playhead button."""
        value = region.start_sec if is_start else region.end_sec
        with ui.row().classes("w-full items-center no-wrap gap-1"):
            field = ui.input(label, value=_format_time(value)).props("dense")
            field.classes("flex-1").tooltip("m:ss.sss, or plain seconds")
            field.on("blur", lambda: self._commit_time(region, card, field, is_start))
            field.on(
                "keydown.enter", lambda: self._commit_time(region, card, field, is_start)
            )
            button = ui.button(
                icon="my_location",
                on_click=lambda: self._set_to_playhead(region, card, field, is_start),
            ).props("flat round dense").tooltip(f"Set {label.lower()} to the playhead")
            if locked:  # base region: always the whole track
                field.disable()
                button.disable()
