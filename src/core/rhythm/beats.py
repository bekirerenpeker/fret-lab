"""Beat This! (CPJKU, MIT): audio -> beat and downbeat times.

Runs the package's model, then either:
- steady tempo (the default): madmom's DBN, which fits beats to a gradually changing tempo with a fixed
  number of beats per bar (the package's "dbn" mode, with the settings exposed);
- otherwise the package's "minimal" post-processing (peaks over 50 %, downbeats moved onto the nearest beat).
The model works on 30 s chunks; they are run one by one here (instead of the package's single call) so
there is progress and the run can be cancelled between chunks.
The checkpoint is read from the models folder (not downloaded by the package into the torch cache).
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soxr
import torch
from beat_this.inference import aggregate_prediction, load_model, split_piece
from beat_this.model.postprocessor import Postprocessor
from beat_this.preprocessing import LogMelSpect

from core.constants import MODELS_FOLDER
from core.model_store.catalog import BEAT_THIS
from core.model_store.store import missing_message
from core.rhythm.settings import TEMPO_CHANGES, RhythmSettings

SAMPLE_RATE = 22050  # the model's input rate (mono)
CHUNK_FRAMES = 1500  # 30 s at 50 frames / s, the length the model was trained on
BORDER_FRAMES = 6  # frames dropped on each side of a chunk (as in the package)
FPS = 50  # model output frames per second
MODEL_SHARE = 0.6  # part of the progress bar for the model (the rest: the steady-tempo step)

ProgressFn = Callable[[float], None]  # 0..1
CancelFn = Callable[[], bool]


class BeatsCancelled(Exception):
    pass


@dataclass
class Beats:
    beats: list[float]  # seconds, every beat
    downbeats: list[float]  # seconds, the beats that start a bar (each one is also in beats)


def model_file(name: str = "final0") -> Path:
    return MODELS_FOLDER / f"beat_this-{name}.ckpt"


_models: dict[str, tuple[torch.nn.Module, LogMelSpect, torch.device]] = {}


def _get_model(name: str) -> tuple[torch.nn.Module, LogMelSpect, torch.device]:
    if name not in _models:
        file = model_file(name)
        if not file.is_file():
            raise RuntimeError(missing_message(BEAT_THIS))
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        _models[name] = (load_model(str(file), device), LogMelSpect(device=device), device)
    return _models[name]


def frame_logits(
    samples: np.ndarray,
    sample_rate: int,
    *,
    model: str = "final0",
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> tuple[torch.Tensor, torch.Tensor]:
    """(frames, channels) audio -> the model's per-frame beat / downbeat logits (50 frames / s)."""
    net, spect_fn, device = _get_model(model)
    audio = samples.mean(axis=1)
    if sample_rate != SAMPLE_RATE:  # soxr, as in the package (results match it exactly)
        audio = soxr.resample(audio, in_rate=sample_rate, out_rate=SAMPLE_RATE)
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    with torch.inference_mode():
        spect = spect_fn(torch.from_numpy(audio).to(device))
        chunks, starts = split_piece(spect, CHUNK_FRAMES, border_size=BORDER_FRAMES, avoid_short_end=True)
        predictions = []
        for i, chunk in enumerate(chunks):
            if should_cancel and should_cancel():
                raise BeatsCancelled()
            out = net(chunk.unsqueeze(0))
            predictions.append({"beat": out["beat"][0], "downbeat": out["downbeat"][0]})
            if on_progress:
                on_progress((i + 1) / len(chunks))
        beat, downbeat = aggregate_prediction(
            predictions, starts, spect.shape[0], CHUNK_FRAMES, BORDER_FRAMES, "keep_first", device
        )
    return beat.float().cpu(), downbeat.float().cpu()


def _steady(beat: torch.Tensor, downbeat: torch.Tensor, settings: RhythmSettings) -> tuple[np.ndarray, np.ndarray]:
    """madmom's DBN on the logits (as in the package's Postprocessor.postp_dbn, with our settings)."""
    from madmom.features.downbeats import DBNDownBeatTrackingProcessor  # slow import, only when needed

    min_bpm, max_bpm = settings.bpm_range()
    dbn = DBNDownBeatTrackingProcessor(
        beats_per_bar=settings.beats_per_bar_options(),
        min_bpm=min_bpm,
        max_bpm=max_bpm,
        fps=FPS,
        transition_lambda=TEMPO_CHANGES.get(settings.tempo_changes, TEMPO_CHANGES["Normal"]),
    )
    # 0 and 1 break the DBN: keep probabilities a bit inside
    epsilon = 1e-5
    beat_prob = beat.double().sigmoid().numpy() * (1 - epsilon) + epsilon / 2
    downbeat_prob = downbeat.double().sigmoid().numpy() * (1 - epsilon) + epsilon / 2
    # columns: "beat but not downbeat", "downbeat" (as suggested by Böck et al.)
    combined = np.vstack((np.maximum(beat_prob - downbeat_prob, epsilon / 2), downbeat_prob)).T
    out = dbn(combined)
    if len(out) == 0:
        return np.zeros(0), np.zeros(0)
    return out[:, 0], out[out[:, 1] == 1][:, 0]


def compute_beats(
    samples: np.ndarray,
    sample_rate: int,
    settings: RhythmSettings,
    *,
    model: str = "final0",
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> Beats:
    """(frames, channels) audio -> Beats. Raises BeatsCancelled if should_cancel() turns true."""
    beat, downbeat = frame_logits(
        samples,
        sample_rate,
        model=model,
        on_progress=(lambda f: on_progress(f * MODEL_SHARE)) if on_progress else None,
        should_cancel=should_cancel,
    )
    if should_cancel and should_cancel():
        raise BeatsCancelled()
    if settings.steady_tempo:
        beats, downbeats = _steady(beat, downbeat, settings)
    else:
        beats, downbeats = Postprocessor(type="minimal")(beat, downbeat)
    if on_progress:
        on_progress(1.0)
    return Beats(beats=[round(float(t), 3) for t in beats], downbeats=[round(float(t), 3) for t in downbeats])
