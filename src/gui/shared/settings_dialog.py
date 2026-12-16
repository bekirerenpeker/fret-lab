from nicegui import app, ui

from gui import settings
from gui.theme import THEMES, current_theme_key, set_theme


def _header(text: str) -> None:
    ui.label(text).classes("text-base font-bold mt-3")
    ui.separator()


def _slider_row(label: str, value: float, low: float, high: float, step: float, unit, on_change) -> None:
    """A label, a slider and its value shown as unit(value); on_change(value) when let go."""
    with ui.row().classes("w-full items-center no-wrap gap-3"):
        ui.label(label).classes("w-40 shrink-0")
        ui.slider(min=low, max=high, step=step, value=value).classes("flex-1").on(
            "update:model-value", lambda e: shown.set_text(unit(e.args)), throttle=0.05
        ).on("change", lambda e: on_change(e.args))
        shown = ui.label(unit(value)).classes("w-12 text-right text-soft")


def settings_dialog() -> None:
    """The app's settings: theme, playback, editing shortcuts. Every change is saved (and the theme shown) at
    once; the playback and shortcut settings are used by the pages opened after."""
    with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full gap-2"):
        with ui.row().classes("w-full items-center no-wrap"):
            ui.label("Settings").classes("text-lg font-bold")
            ui.space()
            ui.button(icon="close", on_click=dialog.close).props("flat round dense")

        # ----- appearance -----
        _header("Appearance")
        ui.select(
            {key: theme.name for key, theme in THEMES.items()},
            label="Theme",
            value=current_theme_key(),
            on_change=lambda e: set_theme(e.value),
        ).classes("w-full")

        # ----- playback -----
        _header("Playback")
        ui.label("Also changed in the players; they remember the last choice.").classes("text-xs text-muted")
        ui.select(
            settings.INSTRUMENTS,
            label="Synth instrument",
            value=settings.instrument(),
            on_change=lambda e: app.storage.general.update({settings.INSTRUMENT_KEY: e.value}),
        ).classes("w-full")
        _slider_row(
            "Speed",
            settings.speed(),
            settings.SPEED_MIN,
            settings.SPEED_MAX,
            settings.SPEED_STEP,
            lambda v: f"{round(v, 2)}x",
            lambda v: app.storage.general.update({settings.SPEED_KEY: round(float(v), 2)}),
        )
        _slider_row(
            "Metronome volume",
            settings.metronome_volume(),
            0,
            1,
            0.05,
            lambda v: f"{round(v * 100)}%",
            lambda v: app.storage.general.update({settings.METRONOME_VOLUME_KEY: float(v)}),
        )

        # ----- editing shortcuts -----
        _header("Editing shortcuts")
        ui.label(
            "Quantized tab: hold the key and move over notes; with Shift held as well, the marks are taken off. "
            "One letter each."
        ).classes("text-xs text-muted")
        keys = {
            settings.HARMONIC_SHORTCUT_KEY: settings.harmonic_shortcut(),
            settings.HIDE_SHORTCUT_KEY: settings.hide_shortcut(),
        }
        inputs: dict[str, ui.input] = {}

        def shortcut_changed(storage_key: str, text: str) -> None:
            letter = (text or "").strip().upper()
            other = next(v for k, v in keys.items() if k != storage_key)
            field = inputs[storage_key]
            if not settings.valid_shortcut(letter):
                field.props('error error-message="A letter A-Z"')
                return
            if letter == other:
                field.props('error error-message="Already used by the other shortcut"')
                return
            field.props(remove="error error-message")
            keys[storage_key] = letter
            app.storage.general[storage_key] = letter
            if field.value != letter:
                field.value = letter

        for storage_key, label in [
            (settings.HARMONIC_SHORTCUT_KEY, "Mark as harmonic"),
            (settings.HIDE_SHORTCUT_KEY, "Hide notes"),
        ]:
            with ui.row().classes("w-full items-center no-wrap gap-3"):
                ui.label(label).classes("w-40 shrink-0")
                inputs[storage_key] = (
                    ui.input(value=keys[storage_key], on_change=lambda e, k=storage_key: shortcut_changed(k, e.value))
                    .props("dense outlined maxlength=1 input-class=text-center")
                    .classes("w-16")
                )

    dialog.on("hide", dialog.delete)
    dialog.open()
