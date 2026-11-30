from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

import numpy as np

# Where a slot sits on the processing page (and in the chain)
BEFORE = "before"  # before separation, runs on the whole mix
SEPARATION = "separation"
PER_STEM = "per_stem"  # runs once per stem tab

MIX_STEM = "mix"  # the single stem group when separation is disabled


def ui(
    label: str,
    *,
    min: float | None = None,
    max: float | None = None,
    step: float | None = None,
    choices: list[str] | None = None,
    help: str | None = None,
) -> dict[str, Any]:
    """UI description of a settings field: field(default=..., metadata=ui(label=...)).

    help: shown as a tooltip (what changing it does, when to use it).
    """
    return {"ui": {"label": label, "min": min, "max": max, "step": step, "choices": choices, "help": help}}


StepProgressFn = Callable[[float], None]  # fraction 0..1 of the current step

# set by the runner while a step runs; long steps report how far along they are through it
_step_progress: ContextVar[StepProgressFn | None] = ContextVar("step_progress", default=None)


def report_step_progress(fraction: float) -> None:
    """Called from inside a long step (e.g. a model) to say how far it is, 0..1."""
    callback = _step_progress.get()
    if callback:
        callback(fraction)


@dataclass
class AudioItem:
    """One audio flowing through the chain."""

    samples: np.ndarray  # (frames, channels), float32
    sample_rate: int
    labels: list[str] = field(default_factory=list)  # what it has become so far, e.g. ["left", "guitar"]


@dataclass
class StepOutput:
    samples: np.ndarray
    label: str | None = None  # None for 1→1 steps


StepFn = Callable[[np.ndarray, int, Any], list[StepOutput]]  # (samples, sample_rate, settings)


@dataclass
class StepDef:
    id: str
    name: str
    settings: type  # the step's settings dataclass
    run: StepFn
    outputs: list[str] = field(default_factory=list)  # labels of a splitting step / stems of a separator; empty = 1→1
    description: str = ""  # shown on the card when this option is picked
    model: str = ""  # its model in the Models manager (core/model_store/catalog.py); "" = needs none


@dataclass
class SlotDef:
    """One card on the page."""

    id: str
    name: str
    section: str  # BEFORE | SEPARATION | PER_STEM
    options: list[StepDef]
    pick_one: bool = False  # True: the user picks one of the options. False: a single step
    description: str = ""  # what the card does, shown on the card
    tip: str = ""  # when to turn it on / leave it off: a tooltip next to the card's name

    def option(self, step_id: str | None) -> StepDef | None:
        """The option with this id, else the first one (None if the slot has no steps yet)."""
        for step in self.options:
            if step.id == step_id:
                return step
        return self.options[0] if self.options else None


# ----- saved chain config (processing.json) -----


@dataclass
class SlotConfig:
    enabled: bool = False
    choice: str | None = None  # chosen step id (pick-one slots); None = first option
    settings: dict[str, dict] = field(default_factory=dict)  # step id -> its settings (kept per option)
    discarded: list[str] = field(default_factory=list)  # output labels / stems to drop


@dataclass
class ChainConfig:
    slots: dict[str, SlotConfig] = field(default_factory=dict)  # before-separation + separation slots, by slot id
    stems: dict[str, dict[str, SlotConfig]] = field(default_factory=dict)  # stem -> per-stem slot id -> config
