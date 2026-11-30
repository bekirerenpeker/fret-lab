"""hFT-Transformer piano model (Sony, ISMIR 2023; code MIT, weights CC BY-NC-SA 4.0): audio -> onset / offset /
frame / velocity grids at 62.5 frames / s, saved in GAPS's raw format, so its notes are picked by gaps.py too.

Running it follows the original amt.py (log-mel features, 128-frame segments with 32 frames of context on
each side, the second, refined output "B"). Its checkpoint is a pickled whole model: only its weights are
taken from it, into our copy of the network (hft_model.py), built with the checkpoint's own settings.
"""

import io
import pickle
from pathlib import Path

import numpy as np
import torch

from core.audio import resample
from core.constants import MODELS_FOLDER
from core.notes import hft_model
from core.models.note import Note
from core.notes.gaps import GapsRaw, create_gaps_notes, save_gaps_raw
from core.notes.raw import CancelFn, ProgressFn, RawCancelled

MODEL_FILE = MODELS_FOLDER / "hft" / "model_016_003.pkl"
BATCH_SIZE = 8  # segments per model call
LOG_OFFSET = 1e-8
MIN_VALUE = float(np.log(LOG_OFFSET))  # the padding value (silence) of the log-mel input

_model: tuple[torch.nn.Module, torch.device] | None = None


class _Unpickler(pickle.Unpickler):
    """Reads the checkpoint's pickled model with our copy of its classes, tensors onto the CPU."""

    def find_class(self, module: str, name: str):
        if module.endswith("model_spec2midi"):
            return getattr(hft_model, name)
        if module == "torch.storage" and name == "_load_from_bytes":
            return lambda b: torch.load(io.BytesIO(b), map_location="cpu", weights_only=False)
        return super().find_class(module, name)


def _get_model() -> tuple[torch.nn.Module, torch.device]:
    global _model
    if _model is None:
        if not MODEL_FILE.is_file():
            raise FileNotFoundError(f"hFT-Transformer model missing: {MODEL_FILE} (install it from Models…)")
        with open(MODEL_FILE, "rb") as f:
            weights = _Unpickler(f).load().state_dict()
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = hft_model.build_model(device)
        model.load_state_dict(weights)
        _model = (model.eval(), device)
    return _model


def _features(audio: np.ndarray) -> np.ndarray:
    """16 kHz mono -> log-mel (frames, 256), as the original's wav2feature."""
    import torchaudio

    mel = torchaudio.transforms.MelSpectrogram(
        sample_rate=hft_model.SAMPLE_RATE, n_fft=2048, win_length=2048, hop_length=hft_model.HOP,
        pad_mode="constant", n_mels=hft_model.N_BINS, norm="slaney",
    )(torch.from_numpy(audio))  # fmt: skip
    return torch.log(mel + LOG_OFFSET).T.numpy()


def compute_hft_raw(
    samples: np.ndarray,
    sample_rate: int,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> GapsRaw:
    audio = resample(samples, sample_rate, hft_model.SAMPLE_RATE).mean(axis=1).astype(np.float32)
    feature = _features(audio)
    n = len(feature)
    frames, margin = hft_model.N_FRAME, hft_model.MARGIN
    padded_len = int(np.ceil(n / frames) * frames)
    x = np.full((margin + padded_len + margin, hft_model.N_BINS), MIN_VALUE, np.float32)
    x[margin : margin + n] = feature
    starts = list(range(0, padded_len, frames))

    model, device = _get_model()
    out = {key: np.zeros((padded_len, hft_model.N_NOTE), np.float32) for key in ("onset", "offset", "frame", "velocity")}
    with torch.no_grad():
        for b in range(0, len(starts), BATCH_SIZE):
            if should_cancel and should_cancel():
                raise RawCancelled()
            batch = starts[b : b + BATCH_SIZE]
            spec = torch.from_numpy(np.stack([x[s : s + margin + frames + margin].T for s in batch])).to(device)
            *_, onset, offset, mpe, velocity = model(spec)  # the refined second output ("B")
            velocity = velocity.argmax(3).float() / (hft_model.N_VELOCITY - 1)
            for k, s in enumerate(batch):
                out["onset"][s : s + frames] = onset[k].cpu().numpy()
                out["offset"][s : s + frames] = offset[k].cpu().numpy()
                out["frame"][s : s + frames] = mpe[k].cpu().numpy()
                out["velocity"][s : s + frames] = velocity[k].cpu().numpy()
            if on_progress:
                on_progress(min(1.0, (b + BATCH_SIZE) / len(starts)))
    grids = {key: value[:n] for key, value in out.items()}
    return GapsRaw(times=np.arange(n) * hft_model.HOP / hft_model.SAMPLE_RATE, **grids)


def save_hft_raw(raw: GapsRaw, file: Path) -> None:
    save_gaps_raw(raw, file, "hft")


def create_hft_notes(raw: GapsRaw, settings, start_sec: float, end_sec: float) -> list[Note]:
    """gaps.py's note picking, minus notes the model gives no loudness (0): the original drops those too."""
    return [n for n in create_gaps_notes(raw, settings, start_sec, end_sec) if n.velocity > 0]
