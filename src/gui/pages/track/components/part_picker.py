from collections.abc import Callable

from nicegui import ui

from core.actions.parts import enabled_parts
from core.models.quantized import QuantizedPart

_picked: dict[str, str] = {}  # track id -> the part picked last (shared by the tabs, kept while the app runs)


def current_part(project_folder: str, track_id: str) -> tuple[QuantizedPart | None, list[QuantizedPart]]:
    """(the part to show: the one picked last if it is still on, else the first one on; all parts that are on).
    The part is None when no part is on (or there are no quantized notes)."""
    parts = enabled_parts(project_folder, track_id)
    picked = _picked.get(track_id)
    part = next((p for p in parts if p.id == picked), parts[0] if parts else None)
    return part, parts


class PartPicker:
    """The Part dropdown at the top of the Sheet Music, Fretting and Tab tabs: the parts that are on. Hidden
    while there's only one. Picking one picks it in all three tabs; on_change runs afterwards."""

    def __init__(self, track_id: str, on_change: Callable[[], object]) -> None:
        self.track_id = track_id
        self.on_change = on_change
        self._updating = False
        self.select = ui.select({}, label="Part", on_change=self._changed).props("dense").classes("w-48")
        self.select.set_visibility(False)

    def update(self, project_folder: str) -> tuple[QuantizedPart | None, str]:
        """Show the parts that are on now, the current one picked. Returns it (None if no part is on) and
        " for <its name>" when there are several (for the tab's messages), else ""."""
        part, parts = current_part(project_folder, self.track_id)
        self._updating = True
        try:
            self.select.set_options({p.id: p.name for p in parts}, value=part.id if part else None)
        finally:
            self._updating = False
        self.select.set_visibility(len(parts) > 1)
        return part, f" for {part.name}" if part and len(parts) > 1 else ""

    def _changed(self, e) -> object:
        if self._updating or e.value is None:
            return None
        _picked[self.track_id] = e.value
        return self.on_change()


def parts_note(parts: list[QuantizedPart]) -> str:
    """For the dialogs' text: " For: Rhythm, Lead." when there are several parts, else ""."""
    return f" For: {', '.join(p.name for p in parts)}." if len(parts) > 1 else ""


def report(done: int, errors: list[str], what: str, error_label: ui.label) -> bool:
    """After a dialog calculated every part (for_enabled_parts): nothing worked -> the errors in the dialog
    (False: it stays open); else a notice with the parts that failed, if any, and True."""
    if not done:
        error_label.set_text(f"Could not {what}: " + "\n".join(errors))
        error_label.set_visibility(True)
        return False
    if errors:
        ui.notify(f"Could not {what} for every part:\n" + "\n".join(errors), type="warning", multi_line=True)
    return True
