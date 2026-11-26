import dataclasses
import inspect
import typing
from collections.abc import Callable
from typing import Any

from nicegui import ui

from core.serialize import class_from_dict, dict_from_class
from gui.shared.confirm_dialog import confirm


def help_icon(text: str | None) -> None:
    """A small (i) icon next to a setting; hovering it shows what the setting does."""
    if text:
        with ui.icon("info_outline", size="xs").classes("text-grey-6 cursor-help shrink-0"):
            ui.tooltip(text).classes("text-body2").props("max-width=320px")


def settings_form(
    settings_cls: type,
    values: dict,
    on_change: Callable[[dict], Any],
    compact: bool = False,
    on_reset: Callable[[], Any] | None = None,
) -> None:
    """Controls for every field of a settings dataclass, built from its field metadata (ui(...)).

    values: the saved settings (missing fields use the dataclass defaults).
    on_change gets the full, updated settings dict (it may be async).
    compact: for narrow places (a sidebar): slider labels above the slider, inputs full width.
    on_reset: adds a "Reset to defaults" button (asks first). on_reset() should save empty settings
    (= all defaults); the form then shows the defaults. It may be async.
    """
    if not dataclasses.fields(settings_cls):
        return  # nothing to show (and nothing to reset)
    defaults = dict_from_class(settings_cls())
    box = ui.column().classes(f"w-full {'gap-1' if compact else 'gap-3'}")

    def build(saved: dict) -> None:
        box.clear()
        with box:
            current = dict_from_class(class_from_dict(settings_cls, saved))
            reset_button: ui.button | None = None

            def changed(name: str, value: Any) -> Any:
                current[name] = value
                if reset_button is not None:
                    reset_button.set_enabled(current != defaults)
                return on_change(dict(current))  # may be a coroutine: NiceGUI awaits what a handler returns

            _fields(settings_cls, current, changed, compact)

            if on_reset is not None:

                async def reset() -> None:
                    if not await confirm("Reset these settings to their defaults?", "Reset"):
                        return
                    result = on_reset()
                    if inspect.isawaitable(result):
                        await result
                    build({})

                with ui.row().classes("w-full justify-end"):
                    reset_button = ui.button("Reset to defaults", icon="restart_alt", on_click=reset).props(
                        "flat dense no-caps size=sm color=grey-8"
                    )
                    reset_button.set_enabled(current != defaults)

    build(values)


def _fields(settings_cls: type, current: dict, changed: Callable[[str, Any], Any], compact: bool) -> None:
    """One control per field; changed(name, value) is called when one changes."""
    width = "flex-1" if compact else None  # control width (compact: fill the row)
    row = "items-center no-wrap gap-1" + (" w-full" if compact else "")
    hints = typing.get_type_hints(settings_cls)

    for f in dataclasses.fields(settings_cls):
        meta = f.metadata.get("ui", {})
        label = meta.get("label") or f.name
        tp = hints[f.name]
        cast = int if tp is int else (lambda v: v)

        def set_value(value: Any, name: str = f.name, cast: Callable = cast) -> Any:
            return changed(name, cast(value))

        help_text = meta.get("help")
        if meta.get("choices"):
            with ui.row().classes(row):
                ui.select(
                    meta["choices"],
                    label=label,
                    value=current[f.name],
                    on_change=lambda e, set_value=set_value: set_value(e.value),
                ).classes(width or "w-64")
                help_icon(help_text)
        elif tp is str:
            with ui.row().classes(row):
                ui.input(
                    label,
                    value=current[f.name],
                    on_change=lambda e, set_value=set_value: set_value(e.value),
                ).classes(width or "w-80")
                help_icon(help_text)
        elif tp is bool:
            with ui.row().classes(row):
                ui.switch(
                    label,
                    value=current[f.name],
                    on_change=lambda e, set_value=set_value: set_value(e.value),
                )
                help_icon(help_text)
        elif meta.get("min") is not None and meta.get("max") is not None:
            if compact:
                with ui.row().classes("w-full items-center no-wrap gap-1 -mb-2"):
                    ui.label(label).classes("text-sm")
                    help_icon(help_text)
            with ui.row().classes(f"w-full items-center no-wrap {'gap-2' if compact else 'gap-4'}"):
                if not compact:
                    with ui.row().classes("w-56 shrink-0 items-center no-wrap gap-1"):
                        ui.label(label)
                        help_icon(help_text)
                slider = ui.slider(
                    min=meta["min"],
                    max=meta["max"],
                    step=meta.get("step") or 1,
                    value=current[f.name],
                ).classes("flex-1")
                ui.label().classes("w-12 text-right").bind_text_from(slider, "value")
                # save when the handle is released, not on every pixel of a drag
                slider.on("change", lambda e, set_value=set_value: set_value(e.args))
        else:
            with ui.row().classes(row):
                ui.number(
                    label,
                    value=current[f.name],
                    on_change=lambda e, set_value=set_value: set_value(e.value),
                ).classes(width or "w-64")
                help_icon(help_text)
