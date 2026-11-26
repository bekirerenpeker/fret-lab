"""Stem separation through audio-separator (models run on the GPU via PyTorch).

audio-separator works on files: the item is written to a temp WAV, separated,
and the stem WAVs are read back. Models are downloaded to MODELS_FOLDER on first use.
"""

import atexit
import logging
import shutil
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

from core.constants import MODELS_FOLDER
from core.processing.models import StepOutput, ui

# The loaded model stays in memory between calls (loading takes ~20 s); only one at a time (VRAM)
_loaded: dict = {"key": None, "separator": None, "work_dir": None}


@atexit.register
def _remove_work_dir() -> None:
    if _loaded["work_dir"]:
        shutil.rmtree(_loaded["work_dir"], ignore_errors=True)


def _separator(model_file: str, overlap: int):
    from audio_separator.separator import Separator  # heavy import (torch): only when separating

    key = (model_file, overlap)
    if _loaded["key"] != key:
        _remove_work_dir()
        _loaded["separator"] = None  # free the old model before loading the new one
        work_dir = Path(tempfile.mkdtemp(prefix="fretlab-separation-"))
        separator = Separator(
            log_level=logging.WARNING,
            model_file_dir=str(MODELS_FOLDER),
            output_dir=str(work_dir),
            normalization_threshold=1.0,  # only scales a stem down if it would clip
            use_autocast=True,  # fp16 on the GPU: about 2x faster, no audible difference
            mdxc_params={
                "segment_size": 256,
                "override_model_segment_size": False,
                "batch_size": None,
                "overlap": overlap,
                "pitch_shift": 0,
            },
        )
        separator.load_model(model_file)
        _loaded.update(key=key, separator=separator, work_dir=work_dir)
    return _loaded["separator"], _loaded["work_dir"]


def _separate(
    samples: np.ndarray, sample_rate: int, model_file: str, stem_names: dict[str, str], overlap: int
) -> list[StepOutput]:
    """Run a model; stem_names maps the model's stem name -> ours (also the output order)."""
    mono = samples.shape[1] == 1
    if mono:  # models expect stereo: duplicate going in, fold back to mono coming out
        samples = np.repeat(samples, 2, axis=1)

    separator, work_dir = _separator(model_file, overlap)
    name = uuid.uuid4().hex
    input_file = work_dir / f"{name}.wav"
    sf.write(input_file, samples, sample_rate, subtype="FLOAT")
    try:
        output_files = separator.separate(str(input_file))
        stems: dict[str, np.ndarray] = {}
        for output_file in output_files:
            path = work_dir / Path(output_file).name
            model_stem = path.stem.removeprefix(f"{name}_(").split(")")[0].lower()
            stem, _ = sf.read(path, dtype="float32", always_2d=True)
            stems[model_stem] = stem
            path.unlink()
    finally:
        input_file.unlink(missing_ok=True)

    outputs = []
    for model_stem, our_stem in stem_names.items():
        stem = stems[model_stem]
        # same length as the input, so everything stays sample-aligned
        stem = np.pad(stem[: len(samples)], ((0, max(0, len(samples) - len(stem))), (0, 0)))
        if mono:
            stem = stem.mean(axis=1, keepdims=True)
        outputs.append(StepOutput(stem, our_stem))
    return outputs


def _overlap_field(default: int):
    return field(default=default, metadata=ui("Overlap (quality vs speed)", min=2, max=16, step=1))


@dataclass
class BSRoformerSWSettings:
    overlap: int = _overlap_field(2)


BS_ROFORMER_SW_STEMS = ["vocals", "guitar", "bass", "drums", "piano", "other"]


def bs_roformer_sw(samples: np.ndarray, sample_rate: int, settings: BSRoformerSWSettings) -> list[StepOutput]:
    return _separate(
        samples,
        sample_rate,
        "BS-Roformer-SW.ckpt",
        {stem: stem for stem in BS_ROFORMER_SW_STEMS},
        settings.overlap,
    )


@dataclass
class MelRoformerKimSettings:
    overlap: int = _overlap_field(2)


MEL_ROFORMER_KIM_STEMS = ["vocals", "instrumental"]


def mel_roformer_kim(samples: np.ndarray, sample_rate: int, settings: MelRoformerKimSettings) -> list[StepOutput]:
    return _separate(
        samples,
        sample_rate,
        "vocals_mel_band_roformer.ckpt",
        {"vocals": "vocals", "other": "instrumental"},
        settings.overlap,
    )
