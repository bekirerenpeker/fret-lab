"""Raw model output -> notes. A port of Basic Pitch's note creation (output_to_notes_polyphonic).

With the default settings the results match the original, except:
- the frequency range keeps every pitch whose frequency is inside min..max (the original drops the top one);
- the melodia trick walks the energy peaks in one sorted pass instead of searching the whole grid
  again for every note (same order, since energies only ever get set to 0), which makes it far faster.

Beyond the original, these are settings (the original has them fixed): gap tolerance (its energy_tol),
inferred onsets, neighbor blocking; and the split step (new) cuts notes at weaker re-plucks.
"""

import numpy as np
from scipy.signal import argrelmax

from core.models.note import Note
from core.notes.raw import FFT_HOP, LOWEST_PITCH, N_PITCHES, SAMPLE_RATE, RawNotes
from core.notes.settings import NoteSettings

FRAMES_PER_SEC = SAMPLE_RATE / FFT_HOP  # ~86
INFER_ONSETS_DIFFS = 2

_PITCH_HZ = 440.0 * 2 ** ((np.arange(N_PITCHES) + LOWEST_PITCH - 69) / 12)

Event = tuple[int, int, int, float]  # (start frame, end frame, pitch column, strength)


def _frames(ms: float) -> int:
    return int(np.round(ms / 1000 * FRAMES_PER_SEC))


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


def _split(events: list[Event], peaks: np.ndarray, frames: np.ndarray, threshold: float, min_len: int) -> list[Event]:
    """Cut notes where their own pitch has another start peak >= threshold (a re-pluck the note ran over).

    A cut is only made if both parts stay longer than min_len frames.
    """
    result: list[Event] = []
    for start, end, col, strength in events:
        cuts = [start]
        for t in np.flatnonzero(peaks[start + 1 : end, col] >= threshold) + start + 1:
            if t - cuts[-1] > min_len and end - t > min_len:
                cuts.append(int(t))
        if len(cuts) == 1:
            result.append((start, end, col, strength))
            continue
        for a, b in zip(cuts, [*cuts[1:], end]):
            result.append((a, b, col, float(frames[a:b, col].mean())))
    return result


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
    if settings.inferred_onsets:
        onsets = _inferred_onsets(onsets, frames)

    frame_thresh = settings.frame_threshold
    min_len = _frames(settings.min_note_ms)
    gap_tol = max(1, _frames(settings.gap_tolerance_ms))  # frames below the threshold before a note ends
    spread = 1 if settings.block_neighbors else 0  # a note also uses up the semitones next to it

    energy = frames.copy()
    below = energy < frame_thresh  # kept in step with energy (energy only ever drops to 0)
    events: list[Event] = []

    def clear(start: int, end: int, col: int) -> None:
        energy[start:end, max(col - spread, 0) : col + spread + 1] = 0
        below[start:end, max(col - spread, 0) : col + spread + 1] = True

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
        while i < n_frames - 1 and k < gap_tol:
            k = k + 1 if column[i] else 0
            i += 1
        i -= k  # back to the last frame above the threshold
        if i - start <= min_len:
            continue
        clear(start, i, col)
        events.append((int(start), int(i), int(col), float(frames[start:i, col].mean())))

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
            while i < n_frames - 1 and k < gap_tol:
                k = k + 1 if energy[i, col] < frame_thresh else 0
                i += 1
            end = i - 1 - k
            clear(mid + 1, i, col)

            i, k = mid - 1, 0
            while i > 0 and k < gap_tol:
                k = k + 1 if energy[i, col] < frame_thresh else 0
                i -= 1
            start = i + 1 + k
            clear(i + 1, mid, col)

            if end - start <= min_len:
                continue
            events.append((start, end, col, float(frames[start:end, col].mean())))

    # 3. split notes at weaker re-plucks of the same pitch
    if settings.split_threshold > 0:
        events = _split(events, peaks, frames, settings.split_threshold, min_len)

    notes = [
        Note(start_sec=float(times[s]), end_sec=float(times[e]), pitch=col + LOWEST_PITCH, velocity=round(v, 3))
        for s, e, col, v in events
    ]
    notes.sort(key=lambda n: (n.start_sec, n.pitch))
    return notes
