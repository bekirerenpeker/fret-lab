"""Runs a chain config on audio.

Start:      the audio, resampled once to 44.1 kHz -> [item]
Before:     flat list; each enabled step maps every item -> its outputs (discarded ones dropped)
Separation: each item -> its stems, regrouped by stem name; disabled -> one group "mix"
Per stem:   each stem group runs its own tab's chain, item by item
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from core.audio import resample
from core.constants import PROCESSING_SAMPLE_RATE
from core.model_store.store import is_installed, missing_message
from core.processing.models import (
    BEFORE,
    MIX_STEM,
    PER_STEM,
    SEPARATION,
    AudioItem,
    ChainConfig,
    SlotConfig,
    SlotDef,
    StepDef,
    StepProgressFn,
    _step_progress,
)
from core.processing.registry import SLOTS
from core.serialize import class_from_dict

ProgressFn = Callable[[str, int, int], None]  # (step name, step index from 1, step count)
CancelFn = Callable[[], bool]  # True = stop


class ChainCancelled(Exception):
    pass


@dataclass
class PreviewTarget:
    """Stop after this slot (card); for a per-stem slot, only run this stem (None = every stem)."""

    slot_id: str
    stem: str | None = None


@dataclass
class Resume:
    """Start a run after this slot (card), from its result (for previews: a result kept from before). stem:
    the stem tab of a per-stem slot (None before / at separation). items: the slot's outputs (at separation:
    every kept stem's)."""

    slot_id: str
    stem: str | None
    items: list[AudioItem]


SlotDoneFn = Callable[[str, str | None, list[AudioItem]], None]  # (slot id, stem or None, its outputs)

Stage = tuple[StepDef, SlotConfig, str]  # an enabled step with its config and its slot's id


def _chosen_step(slot: SlotDef, config: SlotConfig) -> StepDef | None:
    """The step a slot runs, or None if it's disabled / has nothing to run."""
    return slot.option(config.choice) if config.enabled else None


def _kept_outputs(step: StepDef, config: SlotConfig) -> list[str]:
    return [label for label in step.outputs if label not in config.discarded]


def _stem_stages(per_stem_slots: list[SlotDef], config: ChainConfig, stem: str) -> list[Stage]:
    stem_configs = config.stems.get(stem, {})
    stages = []
    for slot in per_stem_slots:
        slot_config = stem_configs.get(slot.id, SlotConfig())
        step = _chosen_step(slot, slot_config)
        if step:
            stages.append((step, slot_config, slot.id))
    return stages


def _after(stages: list[Stage], slot_id: str) -> list[Stage]:
    """The stages after the one of this slot."""
    ids = [s[2] for s in stages]
    return stages[ids.index(slot_id) + 1 :] if slot_id in ids else stages


def run_chain(
    samples: np.ndarray,
    sample_rate: int,
    config: ChainConfig,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
    on_step_progress: StepProgressFn | None = None,
    target: PreviewTarget | None = None,
    slots: list[SlotDef] = SLOTS,
    resume: Resume | None = None,
    on_slot_done: SlotDoneFn | None = None,
) -> dict[str, list[AudioItem]]:
    """Run the chain. Returns stem -> final items (stem "mix" if there's no separation).

    samples: (frames, channels); not used (may be None) with resume. Raises ChainCancelled if should_cancel()
    turns True (checked before every step). on_step_progress gets 0..1 within the current step
    (only from steps that report it, like the separation models). resume: start after that slot, from its
    result (it must be on the way to the target). on_slot_done: called with every slot's result as it is made.
    """
    # ----- which slots run (cut after the target slot for previews) -----
    if target:
        cut = next(i for i, slot in enumerate(slots) if slot.id == target.slot_id)
        slots = slots[: cut + 1]

    before: list[Stage] = []
    separation: Stage | None = None
    per_stem_slots: list[SlotDef] = []
    for slot in slots:
        if slot.section == PER_STEM:
            per_stem_slots.append(slot)
            continue
        slot_config = config.slots.get(slot.id, SlotConfig())
        step = _chosen_step(slot, slot_config)
        if step and slot.section == BEFORE:
            before.append((step, slot_config, slot.id))
        elif step and slot.section == SEPARATION:
            separation = (step, slot_config, slot.id)

    stems = _kept_outputs(separation[0], separation[1]) if separation else [MIX_STEM]
    if target and target.stem and per_stem_slots:
        stems = [s for s in stems if s == target.stem]
    stem_stages = {stem: _stem_stages(per_stem_slots, config, stem) for stem in stems}

    # ----- resuming: skip what the resumed slot's result already holds -----
    separated: list[AudioItem] | None = None  # the separation's result, when resumed from it
    resumed_groups: dict[str, list[AudioItem]] | None = None  # per stem, when resumed from a per-stem slot
    if resume:
        section = next(slot.section for slot in slots if slot.id == resume.slot_id)
        if section == BEFORE:
            before = _after(before, resume.slot_id)
        elif section == SEPARATION:
            before, separated = [], resume.items
        else:
            before, separation = [], None
            stem_stages = {resume.stem: _after(stem_stages.get(resume.stem, []), resume.slot_id)}
            resumed_groups = {resume.stem: resume.items}

    # every model the chain needs must be installed (else audio-separator would download it on its own)
    stages = [*before, *([separation] if separation else []), *(s for ss in stem_stages.values() for s in ss)]
    for step, _, _ in stages:
        if step.model and not is_installed(step.model):
            raise RuntimeError(missing_message(step.model))

    # ----- step count, from the declared outputs (nothing has run yet) -----
    count = 0
    items_now = 1
    for step, slot_config, _ in before:
        count += items_now
        if step.outputs:
            items_now *= len(_kept_outputs(step, slot_config))
    if separation and separated is None:
        count += items_now
    for stages in stem_stages.values():
        stem_items = items_now
        for step, slot_config, _ in stages:
            count += stem_items
            if step.outputs:  # a per-stem step that splits (lead / rhythm)
                stem_items *= len(_kept_outputs(step, slot_config))

    # ----- run -----
    index = 0

    def apply(stage: Stage, items: list[AudioItem]) -> list[AudioItem]:
        nonlocal index
        step, slot_config, _ = stage
        settings = class_from_dict(step.settings, slot_config.settings.get(step.id, {}))
        result = []
        for item in items:
            if should_cancel and should_cancel():
                raise ChainCancelled()
            index += 1
            if on_step_progress:
                on_step_progress(0.0)
            if on_progress:
                on_progress(", ".join([step.name, *item.labels]), index, count)
            for output in step.run(item.samples, item.sample_rate, settings):
                if output.label in slot_config.discarded:
                    continue
                labels = [*item.labels, output.label] if output.label else item.labels
                result.append(AudioItem(output.samples, item.sample_rate, labels))
        return result

    def done(stage: Stage, stem: str | None, items: list[AudioItem]) -> None:
        if on_slot_done:
            on_slot_done(stage[2], stem, items)

    if separated is not None or resumed_groups is not None:
        items = []  # not needed: the run starts at / after the separation
    elif resume:
        items = resume.items  # after a before-separation slot
    else:
        if samples.ndim == 1:
            samples = samples[:, None]
        samples = resample(samples.astype(np.float32, copy=False), sample_rate, PROCESSING_SAMPLE_RATE)
        items = [AudioItem(samples, PROCESSING_SAMPLE_RATE)]

    token = _step_progress.set(on_step_progress)  # lets long steps report progress within the step
    try:
        for stage in before:
            items = apply(stage, items)
            done(stage, None, items)

        if resumed_groups is not None:
            groups = resumed_groups
        elif separation:
            if separated is None:
                separated = apply(separation, items)
                done(separation, None, separated)
            groups = {stem: [item for item in separated if item.labels[-1] == stem] for stem in stems}
        else:
            groups = {stem: items for stem in stems}  # just "mix" (or nothing if a preview targets another stem)

        for stem, stages in stem_stages.items():
            for stage in stages:
                groups[stem] = apply(stage, groups[stem])
                done(stage, stem, groups[stem])
    finally:
        _step_progress.reset(token)

    if not any(groups.values()):
        raise ValueError("Every output was discarded, nothing is left")
    return groups
