"""The MT3 family (multi-instrument, full mixes) through the mt3-infer package: MR-MT3, MT3 (PyTorch) and
YourMT3+. Each writes notes with General MIDI instruments (drums on their own), saved as a note list.

The checkpoints come from the Models manager (models/mt3/...), never from mt3-infer's own download. The
audio is given in pieces of 20 model segments (2.048 s each), so there is progress and cancel in between.
"""

import io
from collections.abc import Callable

import numpy as np

from core.audio import resample
from core.constants import MODELS_FOLDER
from core.model_store.catalog import MR_MT3, MT3_PYTORCH, YOURMT3, YOURMT3_CHECKPOINT
from core.notes.instruments import DRUMS, GM_NAMES
from core.notes.note_list import NoteListRaw, from_notes
from core.notes.raw import CancelFn, ProgressFn, RawCancelled

SAMPLE_RATE = 16000
PIECE = 20 * 256 * 128  # samples: 20 model segments of 256 frames x 128 samples (2.048 s each)

CHECKPOINTS = {  # model -> what mt3-infer loads: a file, or (MT3 PyTorch) a folder with config.json + mt3.pth
    MR_MT3: MODELS_FOLDER / "mt3" / "mr_mt3" / "mt3.pth",
    MT3_PYTORCH: MODELS_FOLDER / "mt3" / "mt3_pytorch",
    YOURMT3: MODELS_FOLDER / "mt3" / "yourmt3" / YOURMT3_CHECKPOINT / "last.ckpt",
}

_loaded: dict = {"key": None, "model": None}


def _patch_yourmt3() -> None:
    """YourMT3's decoder needs transformers' older T5 attention layers (see yourmt3_t5_legacy.py)."""
    from mt3_infer.models.yourmt3.model import t5mod

    from core.notes import yourmt3_t5_legacy

    t5mod.T5LayerSelfAttention = yourmt3_t5_legacy.T5LayerSelfAttention
    t5mod.T5LayerCrossAttention = yourmt3_t5_legacy.T5LayerCrossAttention


def _model(key: str):
    import mt3_infer  # heavy import (transformers): only when running it

    if _loaded["key"] != key:
        mt3_infer.clear_cache()
        _loaded.update(key=None, model=None)  # free the other one first
        if key == YOURMT3:
            _patch_yourmt3()
        _loaded.update(
            key=key,
            model=mt3_infer.load_model(key, checkpoint_path=str(CHECKPOINTS[key]), cache=False, auto_download=False),
        )
    return _loaded["model"]


def _midi_notes(midi, offset: float) -> list[tuple[float, float, int, float, str]]:
    import pretty_midi

    data = io.BytesIO()
    midi.save(file=data)
    data.seek(0)
    notes = []
    for instrument in pretty_midi.PrettyMIDI(data).instruments:
        name = DRUMS if instrument.is_drum else GM_NAMES[instrument.program]
        for n in instrument.notes:
            notes.append((n.start + offset, n.end + offset, n.pitch, n.velocity / 127, name))
    return notes


def _mr_mt3_notes(model, audio: np.ndarray, offset: float) -> list[tuple[float, float, int, float, str]]:
    """MR-MT3: its adapter's MIDI drops the instruments, so the decoded notes are read directly (the same
    decoding as its decode(), without the MIDI step)."""
    from mt3_infer.adapters import vocab_utils

    outputs = model.forward(model.preprocess(audio, SAMPLE_RATE))
    predictions = [
        {"est_tokens": tokens[tokens >= 0], "start_time": float(times[0])}
        for tokens, times in zip(outputs["tokens"], outputs["frame_times"])
        if (tokens >= 0).any()
    ]
    if not predictions:
        return []
    sequence, _, _ = vocab_utils.decode_and_combine_predictions(predictions, model.codec)
    return [
        (n.start_time + offset, n.end_time + offset, n.pitch, n.velocity / 127,
         DRUMS if n.is_drum else GM_NAMES[n.program])
        for n in sequence.notes
    ]  # fmt: skip


def _compute(
    key: str, samples: np.ndarray, sample_rate: int, on_progress: ProgressFn | None, should_cancel: CancelFn | None
) -> NoteListRaw:
    audio = resample(samples, sample_rate, SAMPLE_RATE).mean(axis=1).astype(np.float32)
    model = _model(key)
    notes: list[tuple[float, float, int, float, str]] = []
    starts = list(range(0, len(audio), PIECE))
    for k, start in enumerate(starts):
        if should_cancel and should_cancel():
            raise RawCancelled()
        piece = audio[start : start + PIECE]
        if np.abs(piece).max(initial=0) > 1e-4:  # silence: nothing to find (and some models fail on it)
            if key == MR_MT3:
                notes += _mr_mt3_notes(model, piece, start / SAMPLE_RATE)
            else:
                notes += _midi_notes(model.transcribe(piece, sr=SAMPLE_RATE), start / SAMPLE_RATE)
        if on_progress:
            on_progress((k + 1) / len(starts))
    return from_notes(notes)


def computer(key: str) -> Callable[..., NoteListRaw]:
    """NoteModel.compute for one of the MT3 models."""

    def compute(
        samples: np.ndarray,
        sample_rate: int,
        *,
        on_progress: ProgressFn | None = None,
        should_cancel: CancelFn | None = None,
    ) -> NoteListRaw:
        return _compute(key, samples, sample_rate, on_progress, should_cancel)

    return compute
