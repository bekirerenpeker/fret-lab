from collections.abc import Callable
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
) -> dict[str, Any]:
    """UI description of a settings field: field(default=..., metadata=ui(label=...))."""
    return {"ui": {"label": label, "min": min, "max": max, "step": step, "choices": choices}}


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


@dataclass
class SlotDef:
    """One card on the page."""

    id: str
    name: str
    section: str  # BEFORE | SEPARATION | PER_STEM
    options: list[StepDef]
    pick_one: bool = False  # True: the user picks one of the options. False: a single step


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
