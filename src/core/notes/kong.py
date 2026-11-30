"""Kong piano model (Kong et al., "High-resolution Piano Transcription with Pedals by Regressing Onset and
Offset Times", ByteDance; weights CC BY 4.0 from zenodo.org/records/4034264, code MIT).

The same network as GAPS (GAPS is this model fine-tuned on guitar), so running it, the raw format and the
note picking are gaps.py's; only the weights (the note part of the note + pedal checkpoint) differ.
"""

from pathlib import Path

import numpy as np

from core.constants import MODELS_FOLDER
from core.notes.gaps import GapsRaw, compute_gaps_raw, save_gaps_raw
from core.notes.raw import CancelFn, ProgressFn

MODEL_FILE = MODELS_FOLDER / "kong-piano.pth"


def compute_kong_raw(
    samples: np.ndarray,
    sample_rate: int,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> GapsRaw:
    return compute_gaps_raw(
        samples, sample_rate, on_progress=on_progress, should_cancel=should_cancel, model_file=MODEL_FILE
    )


def save_kong_raw(raw: GapsRaw, file: Path) -> None:
    save_gaps_raw(raw, file, "kong")
