from collections.abc import Callable
from pathlib import Path

from nicegui import run, ui

from core.model_store import store
from core.model_store.catalog import GOOD_FOR, GUITAR_MUSIC, MIX_MUSIC, PIANO_MUSIC, VOICE_MUSIC, CatalogModel
from gui import jobs
from gui.shared.busy import busy_label
from gui.shared.confirm_dialog import confirm_delete


GUITAR_SVG = (Path(__file__).resolve().parents[1] / "static" / "guitar.svg").read_text(encoding="utf-8")
_ICONS = {PIANO_MUSIC: "piano", VOICE_MUSIC: "mic", MIX_MUSIC: "library_music"}  # guitar: GUITAR_SVG


def good_for_row(model: CatalogModel) -> None:
    """Note models: an icon per kind of music with 0-3 dots (how well it does there), then its speed."""
    with ui.row().classes("items-center no-wrap gap-3"):
        for kind, label in GOOD_FOR.items():
            dots = model.good_for.get(kind, 0)
            with ui.row().classes("items-center no-wrap gap-1" + ("" if dots else " opacity-40")):
                if kind == GUITAR_MUSIC:
                    ui.html(GUITAR_SVG).classes("text-soft").style("width: 18px; height: 18px")
                else:
                    ui.icon(_ICONS[kind], size="18px").classes("text-soft")
                ui.label("●" * dots + "○" * (3 - dots)).classes("text-xs text-primary").style("letter-spacing: 1px")
                ui.tooltip(f"{label}: {['not for this', 'usable', 'good', 'very good'][dots]}")
        if model.speed:
            ui.label(model.speed).classes("text-xs text-soft").tooltip(
                f"About {model.speed_sec:.0f} s for a 3-minute song on this computer"
            )


def format_size(mb: float) -> str:
    if mb < 1:
        return "< 1 MB"
    if mb < 1000:
        return f"{mb:.0f} MB"
    return f"{mb / 1000:.1f} GB"


_busy: dict[str, str] = {}  # model id -> what is being done to it ("Deleting…"), shown with a spinner


class ModelCard(ui.column):
    """One model in the Models manager. update_view() redraws only this card, and only when its state changed
    (so the list around it isn't rebuilt: it keeps its scroll position)."""

    def __init__(self, model: CatalogModel, on_change: Callable[[], None]) -> None:
        super().__init__()
        self.classes("w-full gap-0")
        self.model = model
        self.on_change = on_change
        self._shown: tuple | None = None
        self.update_view()

    def _state(self) -> tuple:
        download = jobs.downloads.get(self.model.id)
        progress = (
            (download.state, download.cancel_requested, download.done, download.total, download.error)
            if download
            else None
        )
        return store.is_installed(self.model.id), _busy.get(self.model.id), progress

    def update_view(self) -> None:
        state = self._state()
        if state == self._shown:
            return
        self._shown = state
        self.clear()
        with self:
            _render(self.model, self.on_change)


def _render(model: CatalogModel, on_change: Callable[[], None]) -> None:
    """What it is, licence, size, and install / downloading / delete."""
    installed = store.is_installed(model.id)
    download = jobs.downloads.get(model.id)
    with ui.card().props("flat bordered").classes("w-full p-3 gap-1"):
        with ui.row().classes("w-full items-center no-wrap gap-2"):
            ui.label(model.name).classes("font-medium flex-1")
            if installed:
                ui.badge("Installed").props("color=positive")
        ui.label(model.description).classes("text-sm text-soft")
        if model.good_for:
            good_for_row(model)
        with ui.row().classes("w-full items-center no-wrap gap-3 text-xs text-muted"):
            ui.label(f"Licence: {model.licence}")
            size = store.size_on_disk_mb(model) if installed else model.size_mb
            ui.label(f"Size: {format_size(size)}" if installed else f"Size: about {format_size(size)}")
            ui.space()
            if model.id in _busy:
                busy_label(_busy[model.id])
            elif download and download.state == jobs.RUNNING and download.cancel_requested:
                busy_label("Cancelling…")
            elif download and download.state == jobs.RUNNING:
                ui.button("Cancel", on_click=lambda: _cancel(download, on_change)).props("flat dense size=sm")
            elif installed:
                ui.button("Delete", icon="delete", on_click=lambda: _delete(model, on_change)).props(
                    "flat dense size=sm color=negative"
                )
            else:
                if model.gated:
                    ui.link("Request access", model.gated, new_tab=True).classes("text-xs")
                ui.button("Install", icon="download", on_click=lambda: _install(model, on_change)).props(
                    "dense size=sm"
                )
        if download and download.state == jobs.RUNNING and not download.cancel_requested:
            fraction = download.done / download.total if download.total else 0.0
            ui.linear_progress(value=fraction, show_value=False).props("rounded")
            ui.label(
                f"{format_size(download.done / 1e6)} of {format_size(download.total / 1e6)}"
                if download.total
                else "Installing with pip…" if model.pip_package and not download.done
                else "Starting…"
            ).classes("text-xs text-muted")
        elif download and download.state == jobs.FAILED:
            ui.label(f"Download failed: {download.error}").classes("text-xs text-negative")


def _cancel(download: jobs.Download, on_change: Callable[[], None]) -> None:
    jobs.cancel(download)
    on_change()  # "Cancelling…" until the download stops


def _install(model: CatalogModel, on_change: Callable[[], None]) -> None:
    jobs.start_download(model.id)
    on_change()


async def _delete(model: CatalogModel, on_change: Callable[[], None]) -> None:
    busy = jobs.model_in_use()
    if busy:
        ui.notify(busy, type="warning")
        return
    if not await confirm_delete(model.name):
        return
    _busy[model.id] = "Uninstalling with pip…" if model.pip_package else "Deleting…"
    on_change()
    try:
        await run.io_bound(store.delete, model)  # a pip uninstall takes a few seconds
    except OSError as e:
        ui.notify(f"Could not delete: {e}", type="negative")
    finally:
        _busy.pop(model.id, None)
    on_change()
