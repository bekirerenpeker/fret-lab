from collections.abc import Awaitable, Callable

from nicegui import run, ui

from core.actions.fretting import calculate_fretting, load_fretting, load_fretting_setup
from core.actions.parts import for_enabled_parts
from core.fretting.harmonics import OFFERED_NODES, offered_nodes
from core.fretting.settings import FrettingSetup, default_max_fret
from core.fretting.tunings import BASS_STRING_COUNTS, CUSTOM, PRESETS, STRING_COUNTS, note_name, parse_note
from core.models.track import Track
from gui import state
from gui.pages.track.components.part_picker import current_part, parts_note, report

MAX_CAPO = 12
MAX_FRET_LIMIT = 30
MAX_TRANSPOSE = 24


async def fretting_dialog(track: Track, on_calculated: Callable[[], Awaitable[None]]) -> None:
    """ "Calculate fretting…": the instrument (strings, tuning, capo, max fret; starting from the last used),
    transposing and fitting the notes into its range, Calculate. Gives every note of the score of every part
    that is on (the same setup for each) a string and a fret in the background; on_calculated runs
    afterwards. Starts from the setup of the part shown in the tabs."""
    project_folder = state.project_folder
    if project_folder is None:
        return
    shown, parts = current_part(project_folder, track.guid)
    setup = load_fretting_setup(project_folder, track.guid, shown.id if shown else "all")
    if len(setup.tuning) != setup.strings or setup.strings not in PRESETS:
        setup = FrettingSetup()
    tuning: list[str] = list(setup.tuning)  # the string fields' text, low -> high
    replaces = any(load_fretting(project_folder, track.guid, p.id) is not None for p in parts)

    with ui.dialog() as dialog, ui.card().classes("w-[40rem] max-w-full"):
        ui.label("Calculate fretting").classes("text-lg font-bold")
        ui.label(
            "Gives every note of the score a string and a fret, keeping the hand in few, easy positions. "
            "Uses the notes the sheet music writes (with the settings it was last generated with)."
            + parts_note(parts)
            + (" Replaces the current fretting." if replaces else "")
        ).classes("text-sm text-grey-8")
        with ui.column().classes("w-full gap-3") as form:
            with ui.row().classes("w-full items-center gap-4"):
                ui.label("Strings").classes("text-sm")
                strings_toggle = ui.toggle(
                    {n: f"{n}{' (bass)' if n in BASS_STRING_COUNTS else ''}" for n in STRING_COUNTS},
                    value=setup.strings,
                ).props("dense no-caps")
            options = [*PRESETS[setup.strings], CUSTOM]
            preset_select = ui.select(
                options, label="Tuning", value=setup.preset if setup.preset in options else CUSTOM
            ).classes("w-64")
            ui.label("Open strings, low to high (note + octave, like E2 or F#3)").classes("text-sm text-grey-8")
            fields_row = ui.row().classes("w-full gap-2 no-wrap")
            with ui.row().classes("w-full items-start gap-4"):
                capo_input = ui.number("Capo (fret)", value=setup.capo, min=0, max=MAX_CAPO, step=1, precision=0)
                capo_input.classes("w-36")
                max_fret_input = ui.number(
                    "Max fret", value=setup.max_fret, min=1, max=MAX_FRET_LIMIT, step=1, precision=0
                ).classes("w-36")
                max_fret_input.tooltip("The highest fret on the neck you want used (not counted from the capo).")
            frets_note = ui.label().classes("text-sm text-grey-8")
            ui.separator()
            ui.label("Range").classes("text-sm font-bold")
            with ui.row().classes("w-full items-start gap-4"):
                transpose_input = ui.number(
                    "Transpose (semitones)",
                    value=setup.transpose,
                    min=-MAX_TRANSPOSE,
                    max=MAX_TRANSPOSE,
                    step=1,
                    precision=0,
                ).classes("w-44")
                transpose_input.tooltip(
                    "Moves every note up (+) or down (-) first: 12 = an octave. For music that sits too high or "
                    "too low as a whole, or to play it in another key."
                )
            fit_check = ui.checkbox("Fit notes into the guitar's range", value=setup.fit_range)
            fit_check.tooltip(
                "For music wider than a guitar (piano): notes below the lowest string go up by octaves, "
                "notes above the max fret on the highest string come down by octaves. Notes that land on "
                "one already played there (octave doubles) are dropped."
            )
            range_note = ui.label().classes("text-sm text-grey-8")
            ui.separator()
            ui.label("Harmonics").classes("text-sm font-bold")
            ui.label(
                "Notes marked as harmonics in the Quantized tab (with harmonics on there) are played as natural "
                "harmonics at these nodes, written <12>. <5>, <7>, <12> are preferred; the others are used only "
                "where nothing else works."
            ).classes("text-xs text-grey-7")
            with ui.row().classes("w-full items-center gap-1"):
                ui.label("Allowed:").classes("text-sm text-grey-8 mr-1")
                node_checks = {
                    node: ui.checkbox(f"<{node}>", value=node in setup.harmonic_nodes).props("dense")
                    for node in OFFERED_NODES
                }
            fretted_switch = ui.switch("Fretted harmonics", value=setup.fretted_harmonics)
            fretted_switch.tooltip(
                "A lone note (nothing else within 0.4 s) that the frets don't reach and no allowed natural "
                "harmonic sounds may be played as a fretted harmonic: fretted an octave lower, touched 12 frets "
                "above (past the neck: over the soundhole). Only where it would be left out otherwise."
            )
        error = ui.label().classes("text-sm text-negative whitespace-pre-line")
        error.set_visibility(False)
        with ui.row().classes("w-full items-center no-wrap gap-2 mt-2"):
            with ui.row().classes("items-center gap-2") as running:
                ui.spinner(size="sm")
                ui.label("Calculating…").classes("text-sm text-grey-8")
            running.set_visibility(False)
            ui.space()
            cancel_button = ui.button("Cancel", on_click=dialog.close).props("flat")
            calculate_button = ui.button("Calculate")

    fields: list[ui.input] = []

    def presets() -> dict[str, list[str]]:
        return PRESETS[int(strings_toggle.value)]

    def matching_preset() -> str:
        """The preset the string fields are (by pitch), or Custom."""
        try:
            pitches = [parse_note(t) for t in tuning]
        except ValueError:
            return CUSTOM
        for name, notes in presets().items():
            if pitches == [parse_note(n) for n in notes]:
                return name
        return CUSTOM

    def build_fields() -> None:
        fields.clear()
        fields_row.clear()
        count = len(tuning)
        with fields_row:
            for i, text in enumerate(tuning):
                number = count - i  # tab numbering: 1 = highest
                field = ui.input(f"String {number}", value=text).props("dense").classes("w-20")
                field.on_value_change(lambda e, i=i: field_changed(i, e.value))
                fields.append(field)
        check()

    def field_changed(i: int, text: str) -> None:
        tuning[i] = text
        preset_select.set_value(matching_preset())
        check()

    def preset_changed(name: str) -> None:
        if name == CUSTOM or name not in presets():
            return
        if matching_preset() != name:  # picked from the list (not set because the fields already match it)
            tuning[:] = presets()[name]
            build_fields()

    def strings_changed(count: int) -> None:
        old = len(tuning)
        if max_fret_input.value == default_max_fret(old):  # untouched: the default for the new kind
            max_fret_input.set_value(default_max_fret(count))
        preset_select.set_options([*PRESETS[count], CUSTOM])
        tuning[:] = PRESETS[count]["Standard"]
        preset_select.set_value("Standard")
        build_fields()

    def check() -> bool:
        """Marks invalid string fields, says how many frets are usable; True if it can be calculated."""
        ok = True
        for field, text in zip(fields, tuning):
            try:
                parse_note(text)
                field.props(remove="error")
            except ValueError:
                field.props('error error-message="Like E2"')
                ok = False
        capo, max_fret = capo_input.value, max_fret_input.value
        if capo is None or max_fret is None or not 0 <= capo < max_fret:
            frets_note.set_text("The capo must be below the max fret.")
            frets_note.classes(replace="text-sm text-negative")
            ok = False
        else:
            capo, max_fret = int(capo), int(max_fret)
            fitting = offered_nodes(capo, max_fret)
            for node, check_box in node_checks.items():  # only the nodes on the neck
                check_box.set_visibility(node in fitting)
            frets_note.classes(replace="text-sm text-grey-8")
            if capo and ok:
                sounding = " ".join(note_name(parse_note(t) + capo) for t in tuning)
                frets_note.set_text(f"Frets above the capo: {max_fret - capo}. Open strings sound as {sounding}.")
            else:
                frets_note.set_text(f"Frets used: {max_fret - capo}.")
        range_note.classes(replace="text-sm text-grey-8")
        if transpose_input.value is None:
            range_note.set_text("Enter how many semitones to transpose (0 = none).")
            range_note.classes(replace="text-sm text-negative")
            ok = False
        elif fit_check.value and ok:
            try:
                low, high = _preview_setup().fit_pitches()
                range_note.set_text(f"Notes are fitted between {note_name(low)} and {note_name(high)}.")
            except ValueError:
                range_note.set_text("")
        else:
            range_note.set_text("")
        calculate_button.set_enabled(ok)
        return ok

    def _preview_setup() -> FrettingSetup:
        return FrettingSetup(
            strings=int(strings_toggle.value),
            tuning=list(tuning),
            capo=int(capo_input.value),
            max_fret=int(max_fret_input.value),
        )

    if preset_select.value == CUSTOM:
        preset_select.set_value(matching_preset())
    preset_select.on_value_change(lambda e: preset_changed(e.value))
    strings_toggle.on_value_change(lambda e: strings_changed(int(e.value)))
    capo_input.on_value_change(lambda _: check())
    max_fret_input.on_value_change(lambda _: check())
    transpose_input.on_value_change(lambda _: check())
    fit_check.on_value_change(lambda _: check())
    build_fields()

    def set_running(on: bool) -> None:
        running.set_visibility(on)
        cancel_button.set_enabled(not on)
        calculate_button.set_enabled(not on)
        if on:  # the setup can't change while it runs; no closing by clicking outside / Esc
            form.classes("pointer-events-none opacity-50")
            dialog.props("persistent")
        else:
            form.classes(remove="pointer-events-none opacity-50")
            dialog.props(remove="persistent")

    async def calculate() -> None:
        if not check():
            return
        error.set_visibility(False)
        chosen = FrettingSetup(
            strings=int(strings_toggle.value),
            preset=preset_select.value or CUSTOM,
            tuning=[note_name(parse_note(t)) for t in tuning],
            capo=int(capo_input.value),
            max_fret=int(max_fret_input.value),
            transpose=int(transpose_input.value),
            fit_range=bool(fit_check.value),
            # hidden ones (past the max fret) that are on stay saved, unused
            harmonic_nodes=[node for node, check_box in node_checks.items() if check_box.value],
            fretted_harmonics=bool(fretted_switch.value),
        )
        set_running(True)
        done, errors = await run.io_bound(
            for_enabled_parts,
            project_folder,
            track.guid,
            lambda part_id: calculate_fretting(project_folder, track.guid, chosen, part_id),
        )
        set_running(False)
        if not report(done, errors, "calculate the fretting", error):
            check()
            return
        dialog.close()
        ui.notify("Fretting calculated", type="positive")
        await on_calculated()

    calculate_button.on_click(calculate)
    await dialog
    dialog.delete()
