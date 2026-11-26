"""Model-based cleanup steps (1→1): each runs a model and keeps only the cleaned part."""

from dataclasses import dataclass, field

import numpy as np

from core.processing.models import StepOutput, ui
from core.processing.steps.separation import overlap_field, run_model


def _clean(samples: np.ndarray, sample_rate: int, model_file: str, keep: str, **params: int) -> list[StepOutput]:
    """Run the model and return only its `keep` stem, unlabeled (1→1 step)."""
    [output] = run_model(samples, sample_rate, model_file, {keep: keep}, **params)
    return [StepOutput(output.samples)]


# ----- crowd removal -----


@dataclass
class CrowdRoformerSettings:
    overlap: int = overlap_field(2)


def crowd_roformer(samples: np.ndarray, sample_rate: int, settings: CrowdRoformerSettings) -> list[StepOutput]:
    return _clean(
        samples, sample_rate, "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt", "other", overlap=settings.overlap
    )


# ----- dereverb -----


@dataclass
class DereverbRoformerSettings:
    overlap: int = overlap_field(2)


def dereverb_roformer(samples: np.ndarray, sample_rate: int, settings: DereverbRoformerSettings) -> list[StepOutput]:
    return _clean(
        samples, sample_rate, "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt", "noreverb", overlap=settings.overlap
    )


@dataclass
class UVRDeEchoDeReverbSettings:
    aggression: int = field(
        default=5,
        metadata=ui(
            "Aggression (how hard it removes)",
            min=0,
            max=50,
            step=1,
            help=(
                "How strongly echo and reverb are removed. Higher removes more, but starts eating into "
                "the guitar's own sound and note tails. 5-10 is gentle; try 20 or more for very echoey "
                "recordings and check with a preview."
            ),
        ),
    )


def uvr_deecho_dereverb(
    samples: np.ndarray, sample_rate: int, settings: UVRDeEchoDeReverbSettings
) -> list[StepOutput]:
    return _clean(samples, sample_rate, "UVR-DeEcho-DeReverb.pth", "no reverb", aggression=settings.aggression)


# ----- noise / bleed -----


@dataclass
class DenoiseRoformerSettings:
    overlap: int = overlap_field(2)


def denoise_roformer(samples: np.ndarray, sample_rate: int, settings: DenoiseRoformerSettings) -> list[StepOutput]:
    return _clean(
        samples, sample_rate, "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt", "dry", overlap=settings.overlap
    )


@dataclass
class DenoiseDebleedGaboxSettings:
    overlap: int = overlap_field(2)


def denoise_debleed_gabox(
    samples: np.ndarray, sample_rate: int, settings: DenoiseDebleedGaboxSettings
) -> list[StepOutput]:
    # this model's config names its clean output "Instrumental" (the removed noise / bleed is "Vocals")
    return _clean(
        samples, sample_rate, "mel_band_roformer_denoise_debleed_gabox.ckpt", "instrumental", overlap=settings.overlap
    )
