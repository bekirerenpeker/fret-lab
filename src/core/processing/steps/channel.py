from dataclasses import dataclass

import numpy as np

from core.processing.models import StepOutput


def _require_stereo(samples: np.ndarray, step: str) -> None:
    if samples.shape[1] != 2:
        raise ValueError(f"{step} needs stereo audio, got {samples.shape[1]} channel(s)")


@dataclass
class LRSplitSettings:
    pass


def lr_split(samples: np.ndarray, sample_rate: int, settings: LRSplitSettings) -> list[StepOutput]:
    _require_stereo(samples, "L / R split")
    return [StepOutput(samples[:, 0:1].copy(), "left"), StepOutput(samples[:, 1:2].copy(), "right")]


@dataclass
class MidSideSettings:
    pass


def mid_side(samples: np.ndarray, sample_rate: int, settings: MidSideSettings) -> list[StepOutput]:
    """mid = (L + R) / 2: what's in the center. side = (L - R) / 2: what's panned."""
    _require_stereo(samples, "Mid / Side")
    left, right = samples[:, 0:1], samples[:, 1:2]
    return [StepOutput((left + right) / 2, "mid"), StepOutput((left - right) / 2, "side")]


@dataclass
class MonoMixSettings:
    pass


def mono_mix(samples: np.ndarray, sample_rate: int, settings: MonoMixSettings) -> list[StepOutput]:
    return [StepOutput(samples.mean(axis=1, keepdims=True))]
