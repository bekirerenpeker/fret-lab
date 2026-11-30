"""CREPE melody model (torchcrepe, MIT; the weights come with the package): one pitch at a time.

Raw output, every 10 ms: the pitch (as a MIDI number with cents, e.g. 64.23), how sure the model is that
there is a pitch (confidence 0..1) and the loudness (dB). Notes are cut out of that per region: where
the confidence is high enough, split where the pitch moves to another note or the sound is struck again.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from scipy.ndimage import median_filter

from core.audio import resample
from core.models.note import Note
from core.notes.raw import CancelFn, ProgressFn, RawCancelled
from core.notes.settings import CrepeGenerationSettings, CrepeNoteSettings

SAMPLE_RATE = 16000  # the model's rate
HOP = 160  # 10 ms
FRAMES_PER_SEC = SAMPLE_RATE / HOP
CHUNK = 10 * SAMPLE_RATE  # audio per model call (progress / cancel in between)
LOUDNESS_WINDOW = 1024  # samples, around each frame
FMIN, FMAX = 32.0, 2006.0  # Hz, the model's range (just above its lowest bin, 31.7 Hz: lower breaks torchcrepe)
SILENCE_DB = -60.0  # loudness of a note at velocity 0
HOLD_FRAMES = 3  # the pitch must stay away this long (30 ms) before it counts as a new note
ATTACK_WINDOW = 5  # frames: a loudness jump is measured against the quietest of the frames before


@dataclass
class CrepeRaw:
    times: np.ndarray  # (frames,) seconds
    pitch: np.ndarray  # (frames,) MIDI number with cents
    confidence: np.ndarray  # (frames,) 0..1
    loudness: np.ndarray  # (frames,) dB (0 = full scale)


def compute_crepe_raw(
    samples: np.ndarray,
    sample_rate: int,
    *,
    settings: CrepeGenerationSettings,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> CrepeRaw:
    import torchcrepe  # heavy import: only when running it

    audio = resample(samples, sample_rate, SAMPLE_RATE).mean(axis=1).astype(np.float32)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    decoder = torchcrepe.decode.viterbi if settings.smooth_pitch else torchcrepe.decode.weighted_argmax
    pitches, confidences = [], []
    starts = list(range(0, max(len(audio), 1), CHUNK))
    for k, start in enumerate(starts):
        if should_cancel and should_cancel():
            raise RawCancelled()
        chunk = torch.from_numpy(audio[start : start + CHUNK])[None]
        hz, conf = torchcrepe.predict(
            chunk, SAMPLE_RATE, HOP, FMIN, FMAX, settings.model, decoder,
            return_periodicity=True, batch_size=1024, device=device, pad=True,
        )  # fmt: skip
        hz, conf = hz[0].cpu().numpy(), conf[0].cpu().numpy()
        if k < len(starts) - 1:  # its last frame is the next chunk's first
            hz, conf = hz[:-1], conf[:-1]
        pitches.append(hz)
        confidences.append(conf)
        if on_progress:
            on_progress((k + 1) / len(starts))

    hz = np.concatenate(pitches)
    n = len(hz)
    padded = np.pad(audio, LOUDNESS_WINDOW // 2, mode="reflect" if len(audio) > LOUDNESS_WINDOW else "constant")
    windows = np.lib.stride_tricks.sliding_window_view(padded, LOUDNESS_WINDOW)[::HOP][:n]
    rms = np.sqrt(np.mean(windows.astype(np.float64) ** 2, axis=1))
    loudness = 20 * np.log10(np.maximum(rms, 1e-5))
    return CrepeRaw(
        times=np.arange(n) / FRAMES_PER_SEC,
        pitch=(69 + 12 * np.log2(np.maximum(hz, 1e-3) / 440)).astype(np.float32),
        confidence=np.concatenate(confidences).astype(np.float32),
        loudness=np.pad(loudness, (0, n - len(loudness)), constant_values=-100).astype(np.float32),
    )


def save_crepe_raw(raw: CrepeRaw, file: Path) -> None:
    tmp = file.with_name(file.name + ".tmp")
    with open(tmp, "wb") as f:
        np.savez_compressed(
            f,
            model=np.array("torchcrepe"),
            times=raw.times,
            pitch=raw.pitch,
            confidence=raw.confidence.astype(np.float16),
            loudness=raw.loudness.astype(np.float16),
        )
    tmp.replace(file)


def load_crepe_raw(file: Path) -> CrepeRaw:
    with np.load(file) as data:
        return CrepeRaw(
            times=data["times"],
            pitch=data["pitch"].astype(np.float32),
            confidence=data["confidence"].astype(np.float32),
            loudness=data["loudness"].astype(np.float32),
        )


def create_crepe_notes(raw: CrepeRaw, settings: CrepeNoteSettings, start_sec: float, end_sec: float) -> list[Note]:
    """Notes found in start_sec..end_sec, in time order.

    Voiced = confidence at least the threshold and the pitch inside the range. Each voiced stretch (pitch
    smoothed by a median over the smoothing time) is one note, split where the pitch stays more than the
    split distance away from the note for 30 ms, or the loudness jumps (a new attack on the same pitch).
    """
    first, last = np.searchsorted(raw.times, [start_sec, end_sec])
    times = raw.times[first:last]
    pitch = raw.pitch[first:last]
    loud = raw.loudness[first:last]
    lo = 69 + 12 * np.log2(settings.min_freq_hz / 440)
    hi = 69 + 12 * np.log2(settings.max_freq_hz / 440)
    voiced = (raw.confidence[first:last] >= settings.confidence_threshold) & (pitch >= lo) & (pitch <= hi)
    min_frames = max(1, int(round(settings.min_note_ms / 1000 * FRAMES_PER_SEC)))
    smooth = max(1, int(round(settings.smoothing_ms / 1000 * FRAMES_PER_SEC)) | 1)  # odd
    split = settings.split_cents / 100

    # voiced stretches: [a, b)
    edges = np.diff(np.concatenate([[0], voiced.astype(np.int8), [0]]))
    runs = zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))

    pieces: list[tuple[int, int]] = []  # [a, b) frames of one note
    smoothed = pitch.copy()
    for a, b in runs:
        p = median_filter(pitch[a:b], size=smooth, mode="nearest") if smooth > 1 else pitch[a:b]
        smoothed[a:b] = p
        start, center, away = a, round(float(p[0])), 0
        for i in range(a + 1, b):
            if abs(p[i - a] - center) > split:
                away += 1
                if away >= HOLD_FRAMES:  # moved to another note
                    cut = i - HOLD_FRAMES + 1
                    pieces.append((start, cut))
                    start, center, away = cut, round(float(np.median(p[cut - a : i - a + 1]))), 0
                continue
            away = 0
            if settings.attack_db > 0 and i - start >= max(min_frames, ATTACK_WINDOW):
                if loud[i] - loud[i - ATTACK_WINDOW : i].min() >= settings.attack_db:  # struck again
                    pieces.append((start, i))
                    start = i
        pieces.append((start, b))

    notes = []
    for a, b in pieces:
        if b - a < min_frames:
            continue
        velocity = float(np.clip((loud[a:b].max() - SILENCE_DB) / -SILENCE_DB, 0, 1))
        notes.append(
            Note(
                float(times[a]),
                float(times[b - 1] + 1 / FRAMES_PER_SEC),
                int(round(float(np.median(smoothed[a:b])))),
                round(velocity, 3),
            )
        )
    notes.sort(key=lambda note: (note.start_sec, note.pitch))
    return notes
