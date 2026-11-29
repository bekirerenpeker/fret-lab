from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from math import floor

from core.models.note import Note
from core.models.quantized import Quantized, QuantizedBar, QuantizedNote
from core.models.rhythm import Rhythm
from core.quantize.grid import BeatGrid
from core.quantize.settings import QuantizeSettings
from core.quantize.smart import SmartNote, snap_smart


@dataclass
class _Placed:
    """A note while being quantized: positions in beats from bar 1's start."""

    note: Note
    played: float  # where it was played (beat position, unsnapped)
    start: Fraction  # snapped start
    end: Fraction  # snapped end
    free: bool


def _nearest(position: float, steps: int) -> Fraction:
    """The grid point nearest to a position, on a grid of `steps` per beat (halves round up)."""
    return Fraction(floor(position * steps + 0.5), steps)


def _snap_beat(positions: list[float], settings: QuantizeSettings) -> int:
    """Steps per beat used for the note starts of one beat.

    The coarsest allowed subdivision that has every start within the tolerance. If none does: the one
    that moves them least on average (without triplets that is always the finest one).
    """
    divisions = settings.divisions()
    tolerance = settings.tolerance()
    errors = {d: [abs(p - _nearest(p, d)) for p in positions] for d in divisions}
    for d in divisions:  # coarsest first
        if max(errors[d]) <= tolerance:
            return d
    return min(divisions, key=lambda d: (sum(errors[d]), d))  # ties: the coarser one


def _snap_end(position: float, settings: QuantizeSettings) -> Fraction:
    """The nearest allowed grid point (on any of the allowed subdivisions)."""
    return min((_nearest(position, d) for d in settings.divisions()), key=lambda f: (abs(position - f), f))


def quantize(
    notes: list[Note], rhythm: Rhythm, settings: dict[str, QuantizeSettings]
) -> Quantized:
    """Place notes (in seconds) on the rhythm's beat grid: bar, beat in the bar, length in beats.

    settings: region guid -> that region's settings; each note uses its own region's (note.region),
    defaults if it has none. Only timing changes; the one exception is two notes of the same pitch that
    land on the same spot, which become one (the longer, the stronger).
    """
    grid = BeatGrid(rhythm)
    default = QuantizeSettings()

    # 1. smart snapping (regions with it on, not in free time): each attack on its own, see smart.py
    smart: list[tuple[Note, SmartNote]] = []
    rest: list[Note] = []
    for note in notes:
        s = settings.get(note.region or "", default)
        if s.smart and not s.free_time:
            smart.append((note, SmartNote(grid.to_beats(note.start_sec), grid.to_beats(note.end_sec), note.pitch, s)))
        else:
            rest.append(note)
    placed: list[_Placed] = []
    for (note, item), (start, end) in zip(smart, snap_smart([item for _, item in smart], grid)):
        placed.append(_Placed(note, item.start, start, end, False))

    # 2. the others: note starts grouped per beat (and per region, as each region may snap differently),
    # one subdivision per beat. A start slightly before a beat (within the tolerance) belongs to that beat.
    groups: dict[tuple[int, str | None], list[tuple[Note, float]]] = defaultdict(list)
    for note in rest:
        played = grid.to_beats(note.start_sec)
        s = settings.get(note.region or "", default)
        groups[(floor(played + s.tolerance()), note.region)].append((note, played))
    for (_, region), members in groups.items():
        s = settings.get(region or "", default)
        steps = _snap_beat([played for _, played in members], s)
        for note, played in members:
            start = _nearest(played, steps)
            end = _snap_end(grid.to_beats(note.end_sec), s)
            shortest = Fraction(1, max(s.divisions()))
            placed.append(_Placed(note, played, start, max(end, start + shortest), s.free_time))

    # how far each start was moved, per bar (every note, also the ones merged away below)
    moved: dict[int, list[float]] = defaultdict(list)
    for p in placed:
        moved[grid.bar_at(p.start)[0]].append(abs(p.played - float(p.start)))

    # 3. per pitch: same spot -> one note; a note that runs into the next one is cut where it starts
    placed.sort(key=lambda p: (p.note.pitch, p.start))
    kept: list[_Placed] = []
    merged: dict[int, int] = defaultdict(int)  # bar number -> notes merged away in it
    for p in placed:
        prev = kept[-1] if kept and kept[-1].note.pitch == p.note.pitch else None
        if prev and prev.start == p.start:
            prev.end = max(prev.end, p.end)
            if p.note.velocity > prev.note.velocity:
                prev.note = replace(prev.note, velocity=p.note.velocity)
            merged[grid.bar_at(p.start)[0]] += 1
            continue
        if prev and prev.end > p.start:
            prev.end = p.start
        kept.append(p)

    # 4. bars
    kept.sort(key=lambda p: (p.start, p.note.pitch))
    result: list[QuantizedNote] = []
    free_bars: set[int] = set()
    for p in kept:
        number, bar_start, _ = grid.bar_at(p.start)
        result.append(
            QuantizedNote(number, p.start - bar_start, p.end - p.start, p.note.pitch, p.note.velocity, p.note.region)
        )
        if p.free:
            free_bars.add(number)

    bars: list[QuantizedBar] = []
    if result:
        last_rhythm_bar = len(grid.bar_starts)
        for number in range(min(result[0].bar, 1), max(result[-1].bar, last_rhythm_bar) + 1):
            errors = moved.get(number, [])
            bars.append(
                QuantizedBar(
                    number,
                    grid.bar_beats(number),
                    round(sum(errors) / len(errors), 4) if errors else 0.0,
                    number in free_bars,
                    merged.get(number, 0),
                )
            )
    return Quantized(bars, result)
