"""Smart snapping: each attack (notes struck together) gets its own grid point, chosen by one search over
the whole piece, instead of one grid per beat.

Costs per attack: how far it is moved (measured against how loose this track's timing is), how fine its
point is (on the beat < half beat < triplet < quarter beat < sixth), the time to the attack before it
compared with how it was played, two attacks landing on one point, and triplet + straight points mixed in
one beat. Bars that repeat an earlier bar (similar attacks, similar timing) are snapped from the average
of all their plays, so the repetition settles unclear spots. Ends stop at a later attack they were played
next to, else on the coarsest point that fits.
"""

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

import numpy as np

from core.quantize.grid import BeatGrid
from core.quantize.settings import QuantizeSettings

LEVELS = {1: 0.0, 2: 1.0, 3: 1.5, 4: 2.0, 6: 2.5}  # how fine a point is, by the coarsest grid it is on
W_LEVEL = 1.0  # cost per level at the default snap tolerance (10 %); scales with the region's tolerance
W_MERGE = 3.0  # two separate attacks snapped onto one point
W_MIX = 4.0  # a triplet point and a straight (quarter-beat) point in one beat
GROUP_GAP = 0.45  # in finest-grid steps: starts closer than this are one attack (chord, strum, bass ahead)
GROUP_SPAN = 0.3  # beats: the widest one attack may be
WINDOW = 0.4  # beats: candidate points this close to where the attack was played
SIGMA_DEFAULT, SIGMA_MIN, SIGMA_MAX = 0.06, 0.03, 0.10  # beats: the track's timing looseness
IOI_SIGMA = 1.5  # the time between two attacks may differ this many times the looseness
REPEAT_MATCH = 0.2  # beats: an attack of a repeated bar matches one played this close (with a shared pitch)
REPEAT_SHARE = 0.75  # share of both bars' attacks that must match for the bars to count as repeats
REPEAT_MAX = 4  # at most this many plays strengthen one attack
END_ATTACH = 0.15  # beats: an end played this close to a later attack stops exactly there
END_SIGMA_MIN = 0.15  # beats: ends are looser than starts (how long a note rings matters less)
W_END_LEVEL = 1.5  # an end on a finer point costs this much more than a start


@dataclass
class SmartNote:
    start: float  # played start, beat position
    end: float  # played end, beat position
    pitch: int
    settings: QuantizeSettings


@dataclass
class _Attack:
    members: list[int]  # note indices
    played: float  # beat position (the mean of its notes)
    pitches: int  # bit mask
    settings: QuantizeSettings
    target: float = 0.0  # where it is snapped from: the played position, or the average over repeats
    plays: int = 1


def _level(point: Fraction, divisions: list[int]) -> float:
    frac = point - floor(point)
    return min(LEVELS[d] for d in divisions if (frac * d).denominator == 1)


def _family(point: Fraction) -> int:
    """1: only on a triplet grid (1/3, 1/6...), 2: only on the quarter-beat grid (1/4, 3/4), 0: both / beat."""
    frac = point - floor(point)
    on_quarter, on_sixth = (frac * 4).denominator == 1, (frac * 6).denominator == 1
    return 1 if on_sixth and not on_quarter else 2 if on_quarter and not on_sixth else 0


def _candidates(target: float, divisions: list[int]) -> list[Fraction]:
    points: set[Fraction] = set()
    for d in divisions:
        points.add(Fraction(floor(target * d + 0.5), d))  # always the nearest one
        for m in range(floor((target - WINDOW) * d), ceil((target + WINDOW) * d) + 1):
            if abs(m / d - target) <= WINDOW:
                points.add(Fraction(m, d))
    return sorted(points)


def _group(notes: list[SmartNote]) -> list[_Attack]:
    attacks: list[_Attack] = []
    first = last = 0.0
    for i in sorted(range(len(notes)), key=lambda i: notes[i].start):
        n = notes[i]
        a = attacks[-1] if attacks else None
        gap = GROUP_GAP / max(n.settings.divisions())
        if a and a.settings is n.settings and n.start - last < gap and n.start - first <= GROUP_SPAN:
            a.members.append(i)
            a.pitches |= 1 << n.pitch
        else:
            attacks.append(_Attack([i], 0.0, 1 << n.pitch, n.settings))
            first = n.start
        last = n.start
    for a in attacks:
        a.played = a.target = float(np.mean([notes[i].start for i in a.members]))
    return attacks


def _sigma(attacks: list[_Attack]) -> float:
    """How loose the timing is: the spread of the attacks played near a beat around it."""
    near = [abs(a.played - round(a.played)) for a in attacks]
    near = [d for d in near if d < 0.2]
    if len(near) < 8:
        return SIGMA_DEFAULT
    return float(np.clip(1.4826 * np.median(near), SIGMA_MIN, SIGMA_MAX))


def _repeats(attacks: list[_Attack], grid: BeatGrid) -> None:
    """Attacks of bars that repeat each other are snapped from the average of their plays."""
    bars: dict[int, list[tuple[float, int]]] = {}  # bar -> (offset in the bar, attack index)
    offsets: dict[int, list[float]] = {}  # attack -> its own offset, then the matched ones of repeats
    for k, a in enumerate(attacks):
        number, start, _ = grid.bar_at(round(a.played * 4) / 4)
        bars.setdefault(number, []).append((a.played - start, k))
        offsets[k] = [a.played - start]
    numbers = sorted(bars)
    for x, b1 in enumerate(numbers):
        one = bars[b1]
        if len(one) < 2:
            continue
        for b2 in numbers[x + 1:]:
            two = bars[b2]
            if grid.bar_beats(b1) != grid.bar_beats(b2) or abs(len(one) - len(two)) > (1 - REPEAT_SHARE) * max(len(one), len(two)):
                continue
            pairs, taken = [], set()
            for off1, k1 in one:
                for off2, k2 in two:
                    if k2 not in taken and abs(off1 - off2) <= REPEAT_MATCH and attacks[k1].pitches & attacks[k2].pitches:
                        pairs.append((k1, k2, off1, off2))
                        taken.add(k2)
                        break
            if len(pairs) < REPEAT_SHARE * max(len(one), len(two)):
                continue
            for k1, k2, off1, off2 in pairs:
                offsets[k1].append(off2)
                offsets[k2].append(off1)
    for k, a in enumerate(attacks):
        own = offsets[k]
        if len(own) > 1:
            a.target = a.played + float(np.mean(own)) - own[0]
            a.plays = min(len(own), REPEAT_MAX)


def snap_smart(notes: list[SmartNote], grid: BeatGrid) -> list[tuple[Fraction, Fraction]]:
    """(snapped start, snapped end) per note, in the order given."""
    if not notes:
        return []
    attacks = _group(notes)
    sigma = _sigma(attacks)
    _repeats(attacks, grid)

    # the search: per attack its candidate points, the cheapest way to each from the attack before
    points: list[list[Fraction]] = []
    back: list[np.ndarray] = []
    total = np.zeros(0)
    for k, a in enumerate(attacks):
        divs = a.settings.divisions()
        cand = _candidates(a.target, divs)
        c = np.array([float(p) for p in cand])
        scale = a.settings.snap_tolerance / 10
        own = a.plays * ((a.target - c) / sigma) ** 2 / 2 + W_LEVEL * scale * np.array([_level(p, divs) for p in cand])
        if k == 0:
            total = own
            back.append(np.zeros(len(cand), dtype=int))
        else:
            prev = attacks[k - 1]
            pc = np.array([float(p) for p in points[-1]])
            played_gap = a.target - prev.target
            gap = c[None, :] - pc[:, None]  # (previous, current)
            weight = 1 / max(1.0, played_gap)  # far apart: the gap says less
            trans = weight * ((played_gap - gap) / (IOI_SIGMA * sigma)) ** 2 / 2
            trans = trans + np.where(gap == 0, W_MERGE, 0.0) + np.where(gap < 0, 1e6, 0.0)
            fam_prev = np.array([_family(p) for p in points[-1]])
            fam = np.array([_family(p) for p in cand])
            same_beat = np.floor(pc)[:, None] == np.floor(c)[None, :]
            mixed = (fam_prev[:, None] * fam[None, :] == 2) & same_beat  # one triplet-only, one quarter-only
            trans = trans + np.where(mixed, W_MIX, 0.0)
            full = total[:, None] + trans
            came = np.argmin(full, axis=0)
            total = full[came, np.arange(len(cand))] + own
            back.append(came)
        points.append(cand)

    chosen = [Fraction(0)] * len(attacks)
    i = int(np.argmin(total))
    for k in range(len(attacks) - 1, -1, -1):
        chosen[k] = points[k][i]
        i = int(back[k][i])

    # ends
    played = np.array([a.played for a in attacks])
    end_sigma = max(2 * sigma, END_SIGMA_MIN)
    result: list[tuple[Fraction, Fraction]] = [(Fraction(0), Fraction(0))] * len(notes)
    for k, a in enumerate(attacks):
        start = chosen[k]
        for i in a.members:
            n = notes[i]
            divs = n.settings.divisions()
            shortest = Fraction(1, max(divs))
            near = np.nonzero((np.abs(played - n.end) <= END_ATTACH) & (played > a.played))[0]
            near = [j for j in near if chosen[j] > start]
            if near:
                end = chosen[min(near, key=lambda j: abs(played[j] - n.end))]
            else:
                cand = _candidates(n.end, divs)
                scale = n.settings.snap_tolerance / 10
                end = min(cand, key=lambda p: ((n.end - float(p)) / end_sigma) ** 2 / 2 + W_END_LEVEL * W_LEVEL * scale * _level(p, divs))
            result[i] = (start, max(end, start + shortest))
    return result
