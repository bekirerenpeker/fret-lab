from dataclasses import dataclass, field

import numpy as np

from core.processing.models import StepOutput, ui


def _db_to_gain(db: float) -> float:
    return float(10 ** (db / 20))


@dataclass
class NoiseGateSettings:
    threshold_db: float = field(
        default=-50.0,
        metadata=ui(
            "Threshold (dB)",
            min=-90,
            max=0,
            step=1,
            help=(
                "Anything quieter than this is silenced. Higher (e.g. -40): removes more hiss and bleed, "
                "but can cut soft notes and the ends of notes. Lower (e.g. -60): only removes near-silence."
            ),
        ),
    )
    release_ms: float = field(
        default=100.0,
        metadata=ui(
            "Release (ms)",
            min=1,
            max=1000,
            step=1,
            help=(
                "How long the gate takes to fade out once the sound drops below the threshold. "
                "Longer keeps natural note tails; shorter cuts bleed more tightly but can chop notes."
            ),
        ),
    )


def noise_gate(samples: np.ndarray, sample_rate: int, settings: NoiseGateSettings) -> list[StepOutput]:
    """Silence everything quieter than the threshold.

    The gate opens instantly when the level goes above the threshold, and after the
    last loud sample it fades out over the release time (so notes don't get chopped).
    """
    level = np.abs(samples).max(axis=1)  # loudest channel, per frame
    is_open = level >= _db_to_gain(settings.threshold_db)
    frames = np.arange(len(samples))
    # index of the most recent loud frame, at every frame (-inf before the first one)
    last_open = np.maximum.accumulate(np.where(is_open, frames, -np.inf))
    release_frames = max(1.0, settings.release_ms / 1000 * sample_rate)
    gain = np.clip(1 - (frames - last_open) / release_frames, 0, 1)
    return [StepOutput((samples * gain[:, None]).astype(np.float32))]


@dataclass
class NormalizeSettings:
    peak_db: float = field(
        default=-1.0,
        metadata=ui(
            "Peak (dB)",
            min=-30,
            max=0,
            step=0.5,
            help=(
                "The loudest moment of the track ends up at this level. -1 dB leaves a little headroom; "
                "lower values make the whole track quieter. Only the volume changes, not the sound."
            ),
        ),
    )


def normalize(samples: np.ndarray, sample_rate: int, settings: NormalizeSettings) -> list[StepOutput]:
    """Scale so the loudest sample hits the target peak. Silence stays silence."""
    peak = float(np.abs(samples).max(initial=0))
    if peak == 0:
        return [StepOutput(samples)]
    return [StepOutput((samples * (_db_to_gain(settings.peak_db) / peak)).astype(np.float32))]
