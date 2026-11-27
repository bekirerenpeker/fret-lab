"""Basic Pitch (Spotify, Apache 2.0): audio -> raw note / onset / contour grids.

Runs the official ONNX model directly with onnxruntime, so the basic-pitch package (which needs
TensorFlow and an old numpy on Python 3.12) isn't installed. The windowing matches the package's
run_inference; frame times are computed exactly per window instead of its approximate correction.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort

from core.audio import resample
from core.constants import MODELS_FOLDER

MODEL_FILE = MODELS_FOLDER / "basic_pitch_nmp.onnx"

SAMPLE_RATE = 22050  # the model's input rate (mono)
FFT_HOP = 256  # samples per output frame (~86 frames/s)
WINDOW_SAMPLES = 2 * SAMPLE_RATE - FFT_HOP  # 43844 samples per model call
OVERLAP_FRAMES = 30  # frames shared by neighbouring windows; half is dropped on each side
OVERLAP_SAMPLES = OVERLAP_FRAMES * FFT_HOP
HOP_SAMPLES = WINDOW_SAMPLES - OVERLAP_SAMPLES
BATCH_SIZE = 16  # windows per model call

LOWEST_PITCH = 21  # MIDI number of the first row of the note / onset grids (A0, 27.5 Hz)
N_PITCHES = 88
CONTOUR_BINS_PER_SEMITONE = 3

ProgressFn = Callable[[float], None]  # 0..1
CancelFn = Callable[[], bool]


class RawCancelled(Exception):
    pass


@dataclass
class RawNotes:
    """The model's output for a whole track. Rows = frames, values = probabilities 0..1."""

    times: np.ndarray  # (frames,) start time of each frame in seconds
    note: np.ndarray  # (frames, 88) a note is sounding; column 0 = MIDI 21
    onset: np.ndarray  # (frames, 88) a note starts
    contour: np.ndarray  # (frames, 264) finer pitch (3 bins per semitone), for pitch bends later


_session: ort.InferenceSession | None = None


def _get_session() -> ort.InferenceSession:
    global _session
    if _session is None:
        if not MODEL_FILE.is_file():
            raise FileNotFoundError(f"Basic Pitch model missing: {MODEL_FILE}")
        # the model is tiny, the CPU is fast enough (onnxruntime-gpu here wants a newer CUDA anyway)
        _session = ort.InferenceSession(str(MODEL_FILE), providers=["CPUExecutionProvider"])
    return _session


def compute_raw(
    samples: np.ndarray,
    sample_rate: int,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> RawNotes:
    """(frames, channels) audio -> RawNotes. Raises RawCancelled if should_cancel() turns true."""
    audio = resample(samples, sample_rate, SAMPLE_RATE).mean(axis=1).astype(np.float32)
    n_audio = len(audio)
    # pad the start by half the overlap, so the frames dropped from the first window are padding
    padded = np.concatenate([np.zeros(OVERLAP_SAMPLES // 2, np.float32), audio])
    starts = range(0, len(padded), HOP_SAMPLES)

    session = _get_session()
    keep = slice(OVERLAP_FRAMES // 2, -(OVERLAP_FRAMES // 2))
    note, onset, contour, times = [], [], [], []
    n_windows = len(starts)
    for b in range(0, n_windows, BATCH_SIZE):
        if should_cancel and should_cancel():
            raise RawCancelled()
        batch_starts = starts[b : b + BATCH_SIZE]
        windows = np.zeros((len(batch_starts), WINDOW_SAMPLES, 1), np.float32)
        for i, start in enumerate(batch_starts):
            chunk = padded[start : start + WINDOW_SAMPLES]
            windows[i, : len(chunk), 0] = chunk
        n_out, o_out, c_out = session.run(
            ["StatefulPartitionedCall:1", "StatefulPartitionedCall:2", "StatefulPartitionedCall:0"],
            {"serving_default_input_2:0": windows},
        )
        for i, start in enumerate(batch_starts):
            note.append(n_out[i, keep])
            onset.append(o_out[i, keep])
            contour.append(c_out[i, keep])
            # kept frame j sits at padded sample start + (j + 15) * hop = audio sample start + j * hop
            times.append((start + np.arange(n_out.shape[1] - OVERLAP_FRAMES) * FFT_HOP) / SAMPLE_RATE)
        if on_progress:
            on_progress(min(1.0, (b + len(batch_starts)) / n_windows))

    all_times = np.concatenate(times)
    n_frames = int(np.searchsorted(all_times, n_audio / SAMPLE_RATE))  # drop frames past the end
    return RawNotes(
        times=all_times[:n_frames],
        note=np.concatenate(note)[:n_frames],
        onset=np.concatenate(onset)[:n_frames],
        contour=np.concatenate(contour)[:n_frames],
    )


def save_raw(raw: RawNotes, file: Path) -> None:
    """Write to file (.npz), via a temp file so a crash never leaves a half-written one.

    Grids are stored as float16: plenty for probabilities, half the size.
    """
    tmp = file.with_name(file.name + ".tmp")
    with open(tmp, "wb") as f:
        np.savez_compressed(
            f,
            model=np.array("basic_pitch"),
            times=raw.times,
            note=raw.note.astype(np.float16),
            onset=raw.onset.astype(np.float16),
            contour=raw.contour.astype(np.float16),
        )
    tmp.replace(file)


def load_raw(file: Path) -> RawNotes:
    with np.load(file) as data:
        return RawNotes(
            times=data["times"],
            note=data["note"].astype(np.float32),
            onset=data["onset"].astype(np.float32),
            contour=data["contour"].astype(np.float32),
        )
