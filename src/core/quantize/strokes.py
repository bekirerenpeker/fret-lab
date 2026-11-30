"""Stroke directions (down / up) of strums: the last stage of quantizing, after the split into parts.

A strum is a spot (bar + beat) where at least MIN_STRUM different pitches of one part start. Every note of a
strum gets the same direction (QuantizedNote.stroke) and whether it came from the audio (stroke_sure).

- "pattern" (the pendulum rule): the hand moves down and up all the time, at the finest subdivision strummed
  around (this bar and NEAR_BARS before / after): down on its even steps, up on its odd ones.
- "audio": measured per strum in the audio (see measure_slope), centred on the track's typical value (the
  filters make low notes look a bit early on every strum), mixed with the strums on the same beat in the
  bars around it (weighted by how alike those bars' strum patterns are), and where that is still unsure,
  the pendulum rule.
"""

from collections import defaultdict
from fractions import Fraction

import numpy as np

from core.models.quantized import Quantized
from core.quantize.grid import BeatGrid

STROKES_OFF = "off"
STROKES_PATTERN = "pattern"
STROKES_AUDIO = "audio"
STROKE_CHOICES = {STROKES_OFF: "Off", STROKES_PATTERN: "Pendulum", STROKES_AUDIO: "From audio"}

MIN_STRUM = 3  # different pitches starting together (its own number: it may run without a split)
NEAR_BARS = 2  # bars before / after looked at (pattern, blur)
SUBDIVISIONS = [1, 2, 4, 3, 6, 8, 12]  # steps per beat tried for the pendulum, simplest first

# measuring (seconds around the strum's spot on the grid: wider windows reach into the next strum)
WINDOW_BEFORE = 0.03
WINDOW_AFTER = 0.07
BAND_SEMITONES = 1.0  # each note's band: its fundamental +- this
SLOPE_SCALE = 3.0  # ms per string step (after centring) that counts as a clear direction (score 1)
OWN_WEIGHT = 2.0  # the strum's own score, against up to 1 per neighbour bar
SURE = 0.2  # blurred score at least this far from 0: the audio decides; else the pendulum rule

Strum = tuple[int, Fraction]  # (bar, beat)


def part_strums(quantized: Quantized) -> list[dict[Strum, list]]:
    """Per part: its strums -> their notes."""
    result = []
    for part in quantized.parts:
        at: dict[Strum, list] = defaultdict(list)
        for n in part.notes:
            at[(n.bar, n.beat)].append(n)
        result.append({k: v for k, v in at.items() if len({n.pitch for n in v}) >= MIN_STRUM})
    return result


def strum_key(seconds: float, pitches: list[int]) -> str:
    """How a strum's measurement is cached: its time (ms) and pitches."""
    return f"{round(seconds * 1000)}|{','.join(map(str, pitches))}"


def strum_pitches(notes: list) -> list[int]:
    return sorted({n.pitch for n in notes})


def measure_slope(audio: np.ndarray, sample_rate: int, seconds: float, pitches: list[int], filters: dict) -> float | None:
    """When each pitch starts (its band's envelope crossing half way up its rise) around the strum, and the
    slope of those times over the pitches' order low -> high, in ms per step: > 0 = low strings first
    (down). None if fewer than 3 pitches have a clear start."""
    from scipy.signal import butter, sosfiltfilt

    a, b = int((seconds - WINDOW_BEFORE) * sample_rate), int((seconds + WINDOW_AFTER) * sample_rate)
    if a < 0 or b > len(audio):
        return None
    segment = audio[a:b]
    smooth = np.ones(max(1, int(sample_rate * 0.002)))
    smooth /= len(smooth)
    points = []
    for rank, pitch in enumerate(pitches):
        if pitch not in filters:
            f0 = 440 * 2 ** ((pitch - 69) / 12)
            lo, hi = f0 * 2 ** (-BAND_SEMITONES / 12), min(f0 * 2 ** (BAND_SEMITONES / 12), sample_rate / 2 - 1)
            filters[pitch] = butter(2, [lo, hi], btype="band", fs=sample_rate, output="sos")
        envelope = np.convolve(np.abs(sosfiltfilt(filters[pitch], segment)), smooth, mode="same")
        peak = int(np.argmax(envelope))
        if peak == 0:
            continue
        floor = envelope[: peak + 1].min()
        if envelope[peak] < 3 * floor + 1e-6:
            continue  # no clear rise
        half = floor + 0.5 * (envelope[peak] - floor)
        points.append((rank, int(np.argmax(envelope[: peak + 1] >= half)) / sample_rate * 1000))
    if len(points) < 3:
        return None
    ranks, times = np.array(points, float).T
    return float(np.polyfit(ranks, times, 1)[0])


def _pendulum(beat: Fraction, near_beats: set[Fraction]) -> str:
    beats = near_beats | {beat}
    steps = next((d for d in SUBDIVISIONS if all((b * d).denominator == 1 for b in beats)), SUBDIVISIONS[-1])
    return "down" if round(beat * steps) % 2 == 0 else "up"


def apply_strokes(quantized: Quantized, mode: str, grid: BeatGrid, slopes: dict[str, float | None]) -> None:
    """Give every strum of every part its direction (on its notes). slopes: strum_key -> measure_slope, for
    "audio" (strums missing from it count as unsure)."""
    measured = [s for s in slopes.values() if s is not None]
    centre = float(np.median(measured)) if measured else 0.0
    for strums in part_strums(quantized):
        pattern: dict[int, set[Fraction]] = defaultdict(set)  # bar -> its strummed beats
        for bar, beat in strums:
            pattern[bar].add(beat)
        score: dict[Strum, float] = {}
        if mode == STROKES_AUDIO:
            for (bar, beat), notes in strums.items():
                slope = slopes.get(strum_key(grid.to_sec(grid.position(bar, beat)), strum_pitches(notes)))
                if slope is not None:
                    score[(bar, beat)] = float(np.clip((slope - centre) / SLOPE_SCALE, -1, 1))
        for (bar, beat), notes in strums.items():
            near = range(bar - NEAR_BARS, bar + NEAR_BARS + 1)
            stroke, sure = None, False
            if score:
                total = weight = 0.0
                if (bar, beat) in score:
                    total, weight = OWN_WEIGHT * score[(bar, beat)], OWN_WEIGHT
                for other in near:
                    if other == bar or (other, beat) not in score:
                        continue
                    a, b = pattern[bar], pattern[other]
                    w = len(a & b) / len(a | b)  # how alike the two bars' strum patterns are
                    total += w * score[(other, beat)]
                    weight += w
                blurred = total / weight if weight else 0.0
                if abs(blurred) >= SURE:
                    stroke, sure = ("down" if blurred > 0 else "up"), True
            if stroke is None:
                stroke = _pendulum(beat, {b for other in near for b in pattern.get(other, ())})
            for n in notes:
                n.stroke, n.stroke_sure = stroke, sure
