"""GAPS guitar model: audio -> raw grids (onset, offset, frame, velocity per pitch, 100 frames / s) -> notes.

The note picking also serves hFT-Transformer (hft.py: its own network, the same four grids at 62.5 frames / s).
The Kong piano model (kong.py) is the same network with its original piano weights, so it uses all of this
too (compute_gaps_raw with its own weights file, the same raw format and note picking).

Running the model follows piano_transcription_inference (10 s segments, half overlapping, the middle half
of each kept). Turning the grids into notes is a vectorized port of its RegressionPostProcessor +
note_detection_with_onset_offset_regress: same rules, also with the sub-frame onset / offset timing.
"""

import codecs
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch

from core.audio import resample
from core.constants import MODELS_FOLDER
from core.models.note import Note
from core.notes.gaps_model import FRAMES_PER_SEC, LOWEST_PITCH, N_PITCHES, SAMPLE_RATE, GapsModel
from core.notes.raw import CancelFn, ProgressFn, RawCancelled
from core.notes.settings import GapsNoteSettings, KongNoteSettings

MODEL_FILE = MODELS_FOLDER / "guitar-gaps.pth"
DOWNLOAD_URL = "https://huggingface.co/xavriley/midi-transcription-models/resolve/main/guitar-gaps.pth"

SEGMENT_SAMPLES = 10 * SAMPLE_RATE  # what the model was trained on
BATCH_SIZE = 8
ONSET_NEIGHBOURS = 2  # a start / end peak must rise / fall for this many frames on each side
OFFSET_NEIGHBOURS = 4
MAX_NOTE_SEC = 6  # a note with no end found is ended after this

_PITCH_HZ = 440.0 * 2 ** ((np.arange(N_PITCHES) + LOWEST_PITCH - 69) / 12)


@dataclass
class GapsRaw:
    """The model's output for a whole track. Rows = frames (100 / s), columns = pitches (0 = MIDI 21)."""

    times: np.ndarray  # (frames,) time of each frame in seconds
    onset: np.ndarray  # (frames, 88) "a note starts here", peaks at the start (regression, 0..1)
    offset: np.ndarray  # (frames, 88) "a note ends here", peaks at the end
    frame: np.ndarray  # (frames, 88) a note is sounding
    velocity: np.ndarray  # (frames, 88) how loud a note starting here is (0..1)


_models: dict[Path, tuple[GapsModel, torch.device]] = {}  # weights file -> loaded model (one at a time)


def _load_checkpoint(file: Path) -> dict:
    """The weights, loaded without running any code from the file (weights_only); the checkpoint also
    holds a few numpy arrays (training state), so those plain numpy types are allowed too."""
    from numpy._core.multiarray import _reconstruct

    safe = [(_reconstruct, "numpy.core.multiarray._reconstruct"), np.ndarray, np.dtype, codecs.encode]
    safe += [type(np.dtype(t)) for t in ("float32", "float64", "int64", "int32", "bool")]
    with torch.serialization.safe_globals(safe):
        checkpoint = torch.load(file, map_location="cpu", weights_only=True)
    model = checkpoint["model"]
    return model.get("note_model", model)  # Kong's piano checkpoint: the note part of its note + pedal model


def _get_model(file: Path) -> tuple[GapsModel, torch.device]:
    if file not in _models:
        _models.clear()  # free the other one's memory first
        if not file.is_file():
            raise FileNotFoundError(f"Note model missing: {file} (install it from Models…)")
        model = GapsModel()
        model.load_state_dict(_load_checkpoint(file), strict=True)
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        _models[file] = (model.to(device).eval(), device)
    return _models[file]


def compute_gaps_raw(
    samples: np.ndarray,
    sample_rate: int,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
    model_file: Path = MODEL_FILE,
) -> GapsRaw:
    """(frames, channels) audio -> GapsRaw. Raises RawCancelled if should_cancel() turns true."""
    audio = resample(samples, sample_rate, SAMPLE_RATE).mean(axis=1).astype(np.float32)
    n_audio = len(audio)
    padded = np.zeros(int(np.ceil(n_audio / SEGMENT_SAMPLES)) * SEGMENT_SAMPLES, np.float32)
    padded[:n_audio] = audio
    hop = SEGMENT_SAMPLES // 2
    segments = np.stack([padded[s : s + SEGMENT_SAMPLES] for s in range(0, len(padded) - SEGMENT_SAMPLES + 1, hop)])

    model, device = _get_model(model_file)
    outputs: dict[str, list[np.ndarray]] = {"onset": [], "offset": [], "frame": [], "velocity": []}
    with torch.no_grad():
        for b in range(0, len(segments), BATCH_SIZE):
            if should_cancel and should_cancel():
                raise RawCancelled()
            result = model(torch.from_numpy(segments[b : b + BATCH_SIZE]).to(device))
            for key, value in result.items():
                outputs[key].append(value.cpu().numpy())
            if on_progress:
                on_progress(min(1.0, (b + BATCH_SIZE) / len(segments)))

    n_frames = int(round(n_audio / SAMPLE_RATE * FRAMES_PER_SEC))
    grids = {key: _deframe(np.concatenate(parts))[:n_frames] for key, parts in outputs.items()}
    return GapsRaw(times=np.arange(len(grids["frame"])) / FRAMES_PER_SEC, **grids)


def _deframe(x: np.ndarray) -> np.ndarray:
    """(segments, frames, pitches), half overlapping -> one grid: the middle half of each segment
    (all of the first one's start and the last one's end). Each segment's extra last frame is dropped."""
    if len(x) == 1:
        return x[0]
    x = x[:, :-1]
    n = x.shape[1]
    parts = [x[0, : n * 3 // 4]] + [x[i, n // 4 : n * 3 // 4] for i in range(1, len(x) - 1)] + [x[-1, n // 4 :]]
    return np.concatenate(parts)


def save_gaps_raw(raw: GapsRaw, file: Path, model_id: str = "gaps") -> None:
    """Write to file (.npz) via a temp file; grids as float16."""
    tmp = file.with_name(file.name + ".tmp")
    with open(tmp, "wb") as f:
        np.savez_compressed(
            f,
            model=np.array(model_id),
            times=raw.times,
            onset=raw.onset.astype(np.float16),
            offset=raw.offset.astype(np.float16),
            frame=raw.frame.astype(np.float16),
            velocity=raw.velocity.astype(np.float16),
        )
    tmp.replace(file)


def load_gaps_raw(file: Path) -> GapsRaw:
    with np.load(file) as data:
        return GapsRaw(
            times=data["times"],
            onset=data["onset"].astype(np.float32),
            offset=data["offset"].astype(np.float32),
            frame=data["frame"].astype(np.float32),
            velocity=data["velocity"].astype(np.float32),
        )


# ---------- grids -> notes ----------


def _peaks(reg: np.ndarray, threshold: float, neighbours: int) -> tuple[np.ndarray, np.ndarray]:
    """Where a regression grid has a peak above the threshold that rises for `neighbours` frames before
    it and falls for `neighbours` after it, and the peak's sub-frame shift (Kong et al. section III-D)."""
    n = len(reg)
    is_peak = np.zeros(reg.shape, bool)
    shift = np.zeros(reg.shape, np.float32)
    if n <= 2 * neighbours:
        return is_peak, shift
    mid = slice(neighbours, n - neighbours)
    ok = reg[mid] > threshold
    for i in range(neighbours):
        ok &= reg[neighbours - i : n - neighbours - i] >= reg[neighbours - i - 1 : n - neighbours - i - 1]
        ok &= reg[neighbours + i : n - neighbours + i] >= reg[neighbours + i + 1 : n - neighbours + i + 1]
    is_peak[mid] = ok
    t, k = np.nonzero(is_peak)
    before, at, after = reg[t - 1, k], reg[t, k], reg[t + 1, k]
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(before > after, (after - before) / (at - after), (after - before) / (at - before)) / 2
    shift[t, k] = np.nan_to_num(s)
    return is_peak, shift


def _first_after(candidates: np.ndarray, starts: np.ndarray, never: int) -> np.ndarray:
    """For each start: the first candidate frame > start (sorted candidates), or `never`."""
    if len(candidates) == 0:
        return np.full(len(starts), never)
    idx = np.searchsorted(candidates, starts, side="right")
    return np.where(idx < len(candidates), candidates[np.minimum(idx, len(candidates) - 1)], never)


def create_gaps_notes(
    raw: GapsRaw, settings: GapsNoteSettings, start_sec: float, end_sec: float
) -> list[Note]:
    """Notes found in start_sec..end_sec of the raw output, in time order.

    A note starts at an onset peak. It ends at the first of: the next onset of the same pitch (just
    before it), the frame value dropping to the frame threshold (or the offset peak before that, if it
    is closer to the drop than to the start), 6 s, or the end of the range.
    """
    first, last = np.searchsorted(raw.times, [start_sec, end_sec])
    times = raw.times[first:last]
    n = len(times)
    if n < 2 * OFFSET_NEIGHBOURS + 2:
        return []
    onset_peak, onset_shift = _peaks(raw.onset[first:last], settings.onset_threshold, ONSET_NEIGHBOURS)
    offset_peak, offset_shift = _peaks(raw.offset[first:last], settings.offset_threshold, OFFSET_NEIGHBOURS)
    frame = raw.frame[first:last]
    velocity = raw.velocity[first:last]
    in_range = (_PITCH_HZ >= settings.min_freq_hz) & (_PITCH_HZ <= settings.max_freq_hz)
    min_len = settings.min_note_ms / 1000
    t0 = times[0]

    notes: list[Note] = []
    fps = 1 / float(times[1] - times[0])  # 100 for GAPS / Kong, 62.5 for hFT
    max_frames = int(round(MAX_NOTE_SEC * fps))
    never = n + max_frames + 1
    for col in np.flatnonzero(in_range):
        onsets = np.flatnonzero(onset_peak[:, col])
        if len(onsets) == 0:
            continue
        next_onset = np.append(onsets[1:], never)
        drop = _first_after(np.flatnonzero(frame[:, col] <= settings.frame_threshold), onsets, never)
        off = _first_after(np.flatnonzero(offset_peak[:, col]), onsets, never)
        cap = np.minimum(onsets + max_frames, n - 1)
        for bgn, nxt, fd, oo, cp in zip(onsets, next_onset, drop, off, cap):
            if nxt <= min(fd, cp):  # the same pitch starts again first
                fin, fin_shift = nxt - 1, 0.0
            elif fd <= cp:  # the sound fades (or an offset peak before that)
                fin = oo if oo <= fd and oo - bgn > fd - oo else fd
                fin_shift = float(offset_shift[fin, col])
            else:  # no end found
                fin, fin_shift = cp, float(offset_shift[cp, col])
            start = t0 + (bgn + float(onset_shift[bgn, col])) / fps
            end = t0 + (fin + fin_shift) / fps
            if end - start < max(min_len, 1 / fps):
                continue
            notes.append(Note(float(start), float(end), int(col) + LOWEST_PITCH, round(float(velocity[bgn, col]), 3)))
    notes.sort(key=lambda note: (note.start_sec, note.pitch))
    return notes
