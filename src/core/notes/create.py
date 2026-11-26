"""Raw model output -> notes. A port of Basic Pitch's note creation (output_to_notes_polyphonic).

Same results as the original, two differences:
- the frequency range keeps every pitch whose frequency is inside min..max (the original drops the top one);
- the melodia trick walks the energy peaks in one sorted pass instead of searching the whole grid
  again for every note (same order, since energies only ever get set to 0), which makes it far faster.
"""

import numpy as np
from scipy.signal import argrelmax

from core.models.note import Note
from core.notes.raw import FFT_HOP, LOWEST_PITCH, N_PITCHES, SAMPLE_RATE, RawNotes
from core.notes.settings import NoteSettings

ENERGY_TOL = 11  # frames below the frame threshold before a note counts as ended
INFER_ONSETS_DIFFS = 2

_PITCH_HZ = 440.0 * 2 ** ((np.arange(N_PITCHES) + LOWEST_PITCH - 69) / 12)


def _inferred_onsets(onsets: np.ndarray, frames: np.ndarray) -> np.ndarray:
    """Add onsets where a note's frame energy jumps up (Basic Pitch's get_infered_onsets)."""
    diffs = []
    for n in range(1, INFER_ONSETS_DIFFS + 1):
        shifted = np.concatenate([np.zeros((n, frames.shape[1]), frames.dtype), frames])
        diffs.append(shifted[n:] - shifted[:-n])
    frame_diff = np.min(diffs, axis=0)
    frame_diff[frame_diff < 0] = 0
    frame_diff[:INFER_ONSETS_DIFFS] = 0
    top = frame_diff.max(initial=0)
    if top > 0:
        frame_diff = onsets.max(initial=0) * frame_diff / top  # same scale as the model's onsets
    return np.maximum(onsets, frame_diff)


def _clear(energy: np.ndarray, start: int, end: int, col: int) -> None:
    """Zero a note's frames in its own and both neighbouring pitch columns."""
    energy[start:end, max(col - 1, 0) : col + 2] = 0


def create_notes(raw: RawNotes, settings: NoteSettings, start_sec: float, end_sec: float) -> list[Note]:
    """Notes found in start_sec..end_sec of the raw output, in time order."""
    first, last = np.searchsorted(raw.times, [start_sec, end_sec])
    times = raw.times[first:last]
    frames = raw.note[first:last].copy()
    onsets = raw.onset[first:last].copy()
    n_frames = len(frames)
    if n_frames < 2:
        return []

    out_of_range = (_PITCH_HZ < settings.min_freq_hz) | (_PITCH_HZ > settings.max_freq_hz)
    frames[:, out_of_range] = 0
    onsets[:, out_of_range] = 0
    onsets = _inferred_onsets(onsets, frames)

    frame_thresh = settings.frame_threshold
    min_len = int(np.round(settings.min_note_ms / 1000 * (SAMPLE_RATE / FFT_HOP)))
    energy = frames.copy()
    below = energy < frame_thresh  # kept in step with energy (energy only ever drops to 0)
    events: list[tuple[int, int, int, float]] = []

    # 1. notes that start at a clear onset peak, latest first
    peaks = np.zeros_like(onsets)
    peak_idx = argrelmax(onsets, axis=0)
    peaks[peak_idx] = onsets[peak_idx]
    onset_t, onset_f = np.nonzero(peaks >= settings.onset_threshold)
    for start, col in zip(onset_t[::-1], onset_f[::-1]):
        if start >= n_frames - 1:
            continue
        i, k = start + 1, 0
        column = below[:, col]
        while i < n_frames - 1 and k < ENERGY_TOL:
            k = k + 1 if column[i] else 0
            i += 1
        i -= k  # back to the last frame above the threshold
        if i - start <= min_len:
            continue
        _clear(energy, start, i, col)
        below[start:i, max(col - 1, 0) : col + 2] = True
        events.append((start, i, col, float(frames[start:i, col].mean())))

    # 2. melodia trick: grow notes out of the strongest leftover energy, forward and backward
    if settings.melodia_trick:
        cand = np.flatnonzero(energy > frame_thresh)
        cand = cand[np.argsort(-energy.ravel()[cand], kind="stable")]  # strongest first, ties in grid order
        flat = energy.ravel()
        for idx in cand:
            if flat[idx] <= frame_thresh:  # already used by an earlier note
                continue
            mid, col = divmod(int(idx), N_PITCHES)
            energy[mid, col] = 0

            i, k = mid + 1, 0
            while i < n_frames - 1 and k < ENERGY_TOL:
                k = k + 1 if energy[i, col] < frame_thresh else 0
                i += 1
            end = i - 1 - k
            _clear(energy, mid + 1, i, col)

            i, k = mid - 1, 0
            while i > 0 and k < ENERGY_TOL:
                k = k + 1 if energy[i, col] < frame_thresh else 0
                i -= 1
            start = i + 1 + k
            _clear(energy, i + 1, mid, col)

            if end - start <= min_len:
                continue
            events.append((start, end, col, float(frames[start:end, col].mean())))

    notes = [
        Note(
            start_sec=float(times[s]),
            end_sec=float(times[e]),
            pitch=int(col) + LOWEST_PITCH,
            velocity=round(v, 3),
        )
        for s, e, col, v in events
    ]
    notes.sort(key=lambda n: (n.start_sec, n.pitch))
    return notes
