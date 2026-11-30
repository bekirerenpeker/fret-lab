import json
from collections.abc import Callable

from nicegui import ui

from core.model_store.store import is_installed
from core.processing.models import SlotConfig, SlotDef, StepDef
from gui.pages.process.components.preview_row import PreviewContext, PreviewRow
from gui.pages.process.components.settings_form import help_icon, settings_form
from gui.shared.models_dialog import models_dialog


class StepCard(ui.card):
    """One slot of the chain: enable switch, option dropdown, settings, discard checkboxes.

    Changes are written into slot_config, then on_change() is called (the page saves).
    """

    def __init__(
        self,
        slot: SlotDef,
        slot_config: SlotConfig,
        on_change: Callable[[], None],
        preview: PreviewContext | None = None,
    ) -> None:
        super().__init__()
        self.props("bordered").classes("w-full")
        self.slot_def = slot
        self.config = slot_config
        self.on_change = on_change
        self.preview = preview
        with self:
            self._render()

    def _changed(self, rerender: bool = False) -> None:
        if rerender:
            self._render.refresh()
        self.on_change()

    def _set_enabled(self, enabled: bool) -> None:
        self.config.enabled = enabled
        self._changed(rerender=True)

    def _set_choice(self, step_id: str) -> None:
        self.config.choice = step_id
        self._changed(rerender=True)

    def _set_settings(self, step: StepDef, values: dict) -> None:
        self.config.settings[step.id] = values
        self._changed()

    def _reset_settings(self, step: StepDef) -> None:
        self.config.settings.pop(step.id, None)  # nothing saved = the defaults
        self._changed()

    def _set_kept(self, output: str, kept: bool) -> None:
        if kept:
            self.config.discarded = [o for o in self.config.discarded if o != output]
        elif output not in self.config.discarded:
            self.config.discarded.append(output)
        self._changed(rerender=True)  # re-check which box is the last one left

    @ui.refreshable_method
    def _render(self) -> None:
        slot = self.slot_def
        step = slot.option(self.config.choice)

        with ui.row().classes("w-full items-center no-wrap"):
            ui.label(slot.name).classes("text-lg font-bold")
            help_icon(slot.tip)
            if step is None:
                ui.badge("Coming later").props("outline color=grey")
            ui.space()
            switch = ui.switch(
                value=self.config.enabled and step is not None,
                on_change=lambda e: self._set_enabled(e.value),
            )
            if step is None:
                switch.disable()
        ui.label(slot.description).classes("text-sm text-grey-7")

        if step is None:
            return

        body = ui.column().classes("w-full gap-3")
        if not self.config.enabled:
            body.classes("opacity-50")  # still editable, just shows it won't run
        with body:
            if slot.pick_one:
                select = ui.select(
                    {option.id: option.name for option in slot.options},
                    value=step.id,
                    on_change=lambda e: self._set_choice(e.value),
                ).classes("w-96")
                # the open list shows each option's description under its name, to compare them
                # keyed by name: in the browser NiceGUI's options carry an index as value, not our id
                descriptions = json.dumps({option.name: option.description for option in slot.options})
                missing = json.dumps([o.name for o in slot.options if o.model and not is_installed(o.model)])
                select.add_slot(
                    "option",
                    f"""
                    <q-item v-bind="props.itemProps" style="max-width: 384px"
                        :class="{{ 'text-grey-6': ({missing}).includes(props.opt.label) }}">
                      <q-item-section>
                        <q-item-label>{{{{ props.opt.label }}}}</q-item-label>
                        <q-item-label caption v-if="({missing}).includes(props.opt.label)"
                            class="text-negative">Not installed - Models…</q-item-label>
                        <q-item-label caption>{{{{ ({descriptions})[props.opt.label] }}}}</q-item-label>
                      </q-item-section>
                    </q-item>
                    """,
                )
                if step.description:
                    ui.label(step.description).classes("text-sm")
            if step.model and not is_installed(step.model):
                with ui.row().classes("items-center gap-2 text-negative text-sm"):
                    ui.icon("download", size="18px")
                    ui.label("This model is not installed, so this step can't run.")
                    ui.button("Models…", on_click=lambda: models_dialog(on_close=self._render.refresh)).props(
                        "flat dense size=sm"
                    )

            settings_form(
                step.settings,
                self.config.settings.get(step.id, {}),
                on_change=lambda values: self._set_settings(step, values),
                on_reset=lambda: self._reset_settings(step),
            )

            if step.outputs:
                kept = [o for o in step.outputs if o not in self.config.discarded]
                with ui.row().classes("items-center gap-1"):
                    ui.label("Keep:").classes("text-sm mr-2")
                    for output in step.outputs:
                        checkbox = ui.checkbox(
                            output,
                            value=output in kept,
                            on_change=lambda e, output=output: self._set_kept(output, e.value),
                        )
                        if kept == [output]:
                            checkbox.disable()  # the last remaining output can't be dropped

        if self.preview:
            PreviewRow(slot.id, self.preview, enabled=self.config.enabled)
