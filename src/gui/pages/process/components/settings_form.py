import dataclasses
import typing
from collections.abc import Callable
from typing import Any

from nicegui import ui

from core.serialize import class_from_dict, dict_from_class


def settings_form(settings_cls: type, values: dict, on_change: Callable[[dict], None]) -> None:
    """Controls for every field of a settings dataclass, built from its field metadata (ui(...)).

    values: the saved settings (missing fields use the dataclass defaults).
    on_change gets the full, updated settings dict.
    """
    current: dict[str, Any] = dict_from_class(class_from_dict(settings_cls, values))
    hints = typing.get_type_hints(settings_cls)

    for f in dataclasses.fields(settings_cls):
        meta = f.metadata.get("ui", {})
        label = meta.get("label") or f.name
        tp = hints[f.name]
        cast = int if tp is int else (lambda v: v)

        def set_value(value: Any, name: str = f.name, cast: Callable = cast) -> None:
            current[name] = cast(value)
            on_change(dict(current))

        if meta.get("choices"):
            ui.select(
                meta["choices"],
                label=label,
                value=current[f.name],
                on_change=lambda e, set_value=set_value: set_value(e.value),
            ).classes("w-64")
        elif tp is str:
            ui.input(
                label,
                value=current[f.name],
                on_change=lambda e, set_value=set_value: set_value(e.value),
            ).classes("w-80")
        elif tp is bool:
            ui.switch(
                label,
                value=current[f.name],
                on_change=lambda e, set_value=set_value: set_value(e.value),
            )
        elif meta.get("min") is not None and meta.get("max") is not None:
            with ui.row().classes("w-full items-center no-wrap gap-4"):
                ui.label(label).classes("w-56 shrink-0")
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
            ui.number(
                label,
                value=current[f.name],
                on_change=lambda e, set_value=set_value: set_value(e.value),
            ).classes("w-64")
