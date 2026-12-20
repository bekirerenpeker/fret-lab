"""Giving every note a string and a fret, thinking in fingers.

The state is the hand: each of the 4 fingers on (fret, strings lo..hi) or lifted (one finger across several
strings = a barre / mini barre), plus where the hand is (the index finger's fret, also when nothing is pressed).

Pass 1, per step (a spot where notes start): every way to put its notes on different strings x every way to
finger them, each with what it costs to hold (stretch per finger pair, pinky, barre, height, ...). Pass 2,
forward: for each option, the cheapest path to it from a state kept at the step before: per finger what it
does (stays, slides along its string, moves, is put down), the hand moving, ringing notes cut. Fingers the
option doesn't use stay down where they fit with it. Kept per step: the best BEAM plus the best few per hand
position (so holding a shape and moving around both stay alive). Pass 3: back from the cheapest last state.

Internally strings count from the lowest (0), frets are on the neck (0 = open), fingers 0..3 = index..pinky.
"""

import itertools
from collections.abc import Hashable
from dataclasses import dataclass, field

import numpy as np

from core.fretting.settings import FrettingPreferences
from core.fretting.tunings import BASS_STRING_COUNTS
from core.models.fretting import LEFT_OUT_FIT, LEFT_OUT_RANGE
from core.sheet_music.notation import VOICE_BASS

# ----- the hand -----
REF_FRET = 5  # stretches are counted at this fret (FrettingPreferences.max_stretch)
COMFORT_FRETS = 3  # frets above the index finger it covers without stretching: one finger per fret
FINGERS = 4
# how a stretch is shared between neighbouring fingers (index-middle, middle-ring, ring-pinky): the frets
# (at REF_FRET) each pair may reach past one finger per fret, x (max_stretch - COMFORT_FRETS)
PAIR_EXTRA = (1.0, 0.5, 0.75)
PAIR_WEIGHT = (1.0, 2.0, 1.5)  # what a fret of stretch costs between them (x W_STRETCH)

# ----- search -----
BEAM = 200  # states kept per step (the cheapest) ...
PER_POSITION = 6  # ... plus the cheapest this many per hand position
MAX_OPTIONS = 600  # options per step going into the search (the cheapest to hold)

# ----- holding costs (per step) -----
W_LEAVE_OUT = 40.0  # per note left out
W_STRETCH = 1.0  # per fret (at REF_FRET) two fingers are wider than one finger per fret (x PAIR_WEIGHT)
W_SQUEEZE = 0.3  # per finger squeezed in: two fingers on frets closer than the fingers between them need
W_LOW_FINGER = 0.8  # per fret a finger is below its place with the index finger at the first fret (pinky at 2)
W_TWIST = 0.5  # per string the pinky frets below (bass side of) the index finger, past the next one
W_PINKY = 0.3  # the pinky is used
W_FRETTED = 0.4  # per finger pressing (a barre = one; x prefer_low): open strings are easier
W_BARRE = 0.3  # the index finger across strings
W_PARTIAL_BARRE = 0.4  # another finger across adjacent strings
W_FULL_GRIP = 0.5  # a barre + the three other fingers
W_HEIGHT = 0.12  # per fret the hand is above the first one, while pressing (x prefer_low)
W_BASS_HIGH = 1.0  # per string a bass note is above the lower half of the strings (guitars only)
W_CROSSED = 1.5  # per pair of notes on strings in the other order than their pitches
W_NOT_HARMONIC = 30.0  # a note marked as a harmonic, played as a normal note (< W_LEAVE_OUT)
W_HARMONIC_OTHER = 4.0  # a harmonic at a node not in W_HARMONIC_NODE (19, 24, 4, 9, 16: only when nothing else works)
W_HARMONIC_NODE = {12: 0.2, 7: 0.5, 5: 0.7}  # a harmonic at this node (from the capo)
W_FRETTED_HARMONIC = 1.0  # a fretted (artificial) harmonic: a bit more than a natural one at 5 / 7 / 12

# ----- changing costs (between steps; the finger and hand ones x avoid_moving x the time factor) -----
W_PLACE = 0.6  # a finger put down (from lifted)
W_SLIDE = 0.15  # per fret a finger slides along a string it is on (the guide finger)
W_REGRIP = 0.3  # a finger on the same fret changes the strings it lies across
W_MOVE = 0.6  # a finger lifted and put down elsewhere (= put down) ...
W_MOVE_DIST = 0.1  # ... + per fret and string it goes
W_SHIFT = 0.8  # the hand moves along the neck ...
W_HAND = 0.25  # ... + per fret
FAST_SEC = 0.15  # time factor: 1 + FAST_SEC / (seconds there are + MOVE_TIME_PAD)
MOVE_TIME_PAD = 0.05
W_BARRE_LIFT = 2.0  # an open string played under the barre held just before (lifting it, or part of it)
W_CUT = 2.5  # per note that should still ring and is cut (x let_ring)
W_OTHER_STRING = 0.8  # the same pitch as the step before (or still ringing), on another string
RING_EPS = 0.02  # seconds: a note ending this close to the next step doesn't count as cut

# ----- legato (two single notes in a row on one string, the first ringing up to the second) -----
W_LEGATO = 0.8  # a hammer-on / pull-off / slide instead of picking the note (x use_legato)
LEGATO_SEC = 0.25  # at most this long between the two steps' starts (x use_legato: 0.5 s at 100)
LEGATO_GAP = 0.05  # seconds the first note may stop before the second starts
LEGATO_SLIDE = 5  # frets a shape may slide
SLIDE_RESHAPE = 1  # frets the gaps between a sliding shape's notes may change by (5-7 -> 7-10 is still a slide)
LEGATO_MARKS = {1: "h", 2: "p", 3: "s"}

# ----- problems -----
BIG_STRETCH = 0.5  # frets (at REF_FRET) wider than one finger per fret
HARD_JUMP_FRETS = 3
HARD_JUMP_SPEED = 12.0  # frets per second


@dataclass
class NoteIn:
    step: Hashable  # notes with the same step start together (sortable: the score position)
    start_sec: float
    end_sec: float  # when it really stops ringing
    pitch: int
    voice: str
    region: str | None
    # marked as a natural harmonic: where one sounds its pitch, [(string index, low first; node from the capo)]
    harmonics: list[tuple[int, int]] = field(default_factory=list)
    fretted_harmonic: bool = False  # may be played as a fretted harmonic (fretted an octave lower, touched 12 above)


@dataclass
class NoteOut:
    string: int  # 1 = highest (as in tab); 0 = left out
    fret: int  # from the capo; -1 = left out (a harmonic: its node)
    reason: str = ""  # why it was left out
    harmonic: bool = False  # played as a natural harmonic
    artificial: bool = False  # played as a fretted harmonic: fret pressed, touched 12 frets above
    legato: str | None = None  # reached from the note before on its string: "h" hammer-on, "p" pull-off, "s" slide


@dataclass
class StepOut:
    first_note: int  # index of the step's first note (in the order the notes were given)
    position: int  # index finger's fret, from the capo
    reach: int  # highest fret covered, from the capo
    fretted: bool
    big_stretch: bool
    hard_jump: bool  # the move here from the step before
    # the hand here, whole from the first step of a stretch where it only grows (strings 1 = highest, frets
    # from the capo), for the fretboard:
    barre: list[int]  # [fret, 1, last string]: the index finger from the highest string down; [] = none
    partials: list[list[int]]  # [[fret, from string, to string], ...]: a finger across adjacent strings
    held: list[list[int]]  # [[string, fret], ...]: every string pressed (the barre's too)
    fingers: list[list[int]]  # [[finger 1-4, fret, from string, to string], ...]: every finger down


@dataclass
class FretResult:
    notes: list[NoteOut]  # one per input note, same order
    steps: list[StepOut]


def _multiplier(value: float) -> float:
    """A 0-100 preference -> a weight factor (50 = 1)."""
    return max(0.0, value) / 50


class _Neck:
    """Frets of the instrument, real fret spacing, and the hand's limits."""

    def __init__(self, open_pitches: list[int], capo: int, max_fret: int) -> None:
        self.open = open_pitches  # with the capo
        self.capo = capo
        self.max_fret = max_fret
        self.positions = np.arange(capo + 1, max_fret + 1)
        frets = np.arange(max_fret + FINGERS + 2)
        self.spans = self.span(frets[:, None], frets[None, :])  # (F, F) fret low -> fret high, as frets at REF_FRET
        self._tops: dict[float, np.ndarray] = {}
        self._limits: dict[float, np.ndarray] = {}
        self.fingerings: dict[tuple, list[_Fingering]] = {}  # cache: the same notes come back often

    @staticmethod
    def span(low: np.ndarray | float, high: np.ndarray | float) -> np.ndarray:
        """How wide the hand is from fret low to fret high, as frets at REF_FRET (wire positions)."""
        width = 2.0 ** (-np.asarray(low, dtype=float) / 12) - 2.0 ** (-np.asarray(high, dtype=float) / 12)
        rest = np.maximum(2.0 ** (-REF_FRET / 12) - width, 1e-9)
        return -12 * np.log2(rest) - REF_FRET

    def excess(self, low: np.ndarray | int, high: np.ndarray | int, fingers: np.ndarray | int) -> np.ndarray:
        """How much wider (frets at REF_FRET) fingers `fingers` apart on frets low <= high are than one finger
        per fret there. Negative: closer."""
        low, high = np.asarray(low), np.asarray(high)
        return self.spans[low, high] - self.spans[low, np.minimum(low + np.asarray(fingers), len(self.spans) - 1)]

    def tops(self, max_stretch: float) -> np.ndarray:
        """For each fret p (index 0..max_fret): the highest fret reached with the index finger at p."""
        if max_stretch not in self._tops:
            extra = max(max_stretch - COMFORT_FRETS, 0.0)
            frets = np.arange(self.max_fret + 1)
            top = frets + COMFORT_FRETS
            for f in frets:
                while top[f] + 1 <= self.max_fret and self.excess(f, top[f] + 1, COMFORT_FRETS) <= extra + 1e-6:
                    top[f] += 1
            self._tops[max_stretch] = np.minimum(top, self.max_fret)
        return self._tops[max_stretch]

    def limits(self, max_stretch: float) -> np.ndarray:
        """(4, 4): how far past one finger per fret finger a may be from finger b (frets at REF_FRET)."""
        if max_stretch not in self._limits:
            extra = max(max_stretch - COMFORT_FRETS, 0.0)
            limit = np.zeros((FINGERS, FINGERS))
            for a in range(FINGERS):
                for b in range(a + 1, FINGERS):
                    limit[a, b] = limit[b, a] = min(sum(PAIR_EXTRA[a:b]) * extra, extra)
            self._limits[max_stretch] = limit
        return self._limits[max_stretch]


@dataclass
class _Fingering:
    """One way to finger a step's notes."""

    fret: tuple[int, ...]  # per finger: its fret (a touch: the node), 0 = not used
    lo: tuple[int, ...]  # per finger: the strings it lies across, lo..hi
    hi: tuple[int, ...]
    touch: tuple[bool, ...]  # per finger: touching a natural harmonic (pressing nothing; lifted after)
    cost: float  # holding cost of the fingers (without what depends on the preferences)
    pressing: int  # fingers pressing
    anchor: int  # the index finger's fret (where it is or would be), -1 = no finger used
    stretch: float  # the widest stretch past one finger per fret (frets at REF_FRET)


def _runs(strings: list[int]) -> list[list[int]]:
    """Sorted strings -> runs of adjacent ones."""
    runs: list[list[int]] = []
    for s in strings:
        if runs and s == runs[-1][-1] + 1:
            runs[-1].append(s)
        else:
            runs.append([s])
    return runs


def _fingerings(
    press: tuple[tuple[int, int], ...],
    touch: tuple[tuple[int, int], ...],
    opens: tuple[int, ...],
    neck: _Neck,
    max_stretch: float,
) -> list[_Fingering]:
    """Every way to finger these notes: press (string, fret) pressed, touch (string, node) natural harmonics,
    opens strings played open. A finger may lie across adjacent strings on one fret (played there); the index
    finger may barre from its lowest note's string up to the highest string (2+ notes on its fret, no open
    string or harmonic under it). Higher fingers never on lower frets; on one fret the lower finger is on the
    lower string. [] if they can't be fingered."""
    key = (press, touch, opens, max_stretch)
    if key in neck.fingerings:
        return neck.fingerings[key]
    n = len(neck.open)
    if not press and not touch:
        found = [_Fingering((0,) * FINGERS, (0,) * FINGERS, (0,) * FINGERS, (False,) * FINGERS, 0.0, 0, -1, 0.0)]
        neck.fingerings[key] = found
        return found
    limits = neck.limits(max_stretch)
    lowest = min((f for _, f in press), default=None)
    blocked = set(opens) | {s for s, _ in touch}
    groups: dict[tuple[int, bool], list[int]] = {}
    for s, f in press:
        groups.setdefault((f, False), []).append(s)
    for s, h in touch:
        groups.setdefault((h, True), []).append(s)
    # per group, the ways to lay fingers on it: units (fret, lo, hi, touch, barre)
    variants: list[list[list[tuple[int, int, int, bool, bool]]]] = []
    for (f, t), strings in sorted(groups.items()):
        strings.sort()
        ways = [[(f, s, s, t, False) for s in strings]]
        runs = _runs(strings)
        if any(len(r) > 1 for r in runs):
            ways.append([(f, r[0], r[-1], t, False) for r in runs])
        if (
            not t
            and f == lowest
            and len(strings) >= 2
            and not (len(runs) == 1 and strings[-1] == n - 1)  # = the run across them
            and not any(b >= strings[0] for b in blocked)
        ):
            ways.append([(f, strings[0], n - 1, False, True)])
        variants.append(ways)

    found: list[_Fingering] = []
    for combo in itertools.product(*variants):
        units = sorted((u for way in combo for u in way), key=lambda u: (u[0], u[1]))
        count = len(units)
        if count > FINGERS:
            continue
        barred = any(u[4] for u in units)
        if barred and not units[0][4]:
            continue  # a harmonic below the barre's fret
        frets = np.array([u[0] for u in units])
        for chosen in itertools.combinations(range(FINGERS), count):
            if barred and chosen[0] != 0:
                continue
            fingers = np.array(chosen)
            # every pair within its limit
            a, b = np.triu_indices(count, 1)
            if count > 1 and np.any(neck.excess(frets[a], frets[b], fingers[b] - fingers[a]) > limits[fingers[a], fingers[b]] + 1e-6):
                continue
            cost = 0.0
            widest = 0.0
            for i in range(count - 1):
                fa, fb, ca, cb = int(frets[i]), int(frets[i + 1]), chosen[i], chosen[i + 1]
                ex = float(neck.excess(fa, fb, cb - ca))
                if ex > 0:
                    cost += W_STRETCH * float(np.mean(PAIR_WEIGHT[ca:cb])) * ex
                    widest = max(widest, ex)
                cost += W_SQUEEZE * max(0, (cb - ca) - (fb - fa) - 1)
            per = {c: u for c, u in zip(chosen, units)}
            if 3 in per:
                cost += W_PINKY
            for c, u in per.items():
                if u[2] > u[1] and not u[3]:
                    cost += W_BARRE if c == 0 else W_PARTIAL_BARRE
            if barred and count == FINGERS:
                cost += W_FULL_GRIP
            if 0 in per and 3 in per and not per[0][3] and not per[3][3]:
                cost += W_TWIST * max(0, per[0][1] - per[3][2] - 1)
            fret = [0] * FINGERS
            lo = [0] * FINGERS
            hi = [0] * FINGERS
            touching = [False] * FINGERS
            for c, u in per.items():
                fret[c], lo[c], hi[c], touching[c] = u[0], u[1], u[2], u[3]
            anchor = min(u[0] - c for c, u in per.items())
            cost += W_LOW_FINGER * max(0, neck.capo + 1 - anchor)
            anchor = max(neck.capo + 1, anchor)
            pressing = sum(1 for u in units if not u[3])
            found.append(
                _Fingering(tuple(fret), tuple(lo), tuple(hi), tuple(touching), cost, pressing, anchor, widest)
            )
    neck.fingerings[key] = found
    return found


@dataclass
class _Options:
    """A step's options (O of them, k notes): arrays, one row per option."""

    strings: np.ndarray  # (O, k) string of each note, -1 = left out
    frets: np.ndarray  # (O, k) fret on the neck, 0 = open (a harmonic too: it presses nothing), -1 = left out
    nodes: np.ndarray  # (O, k) a harmonic's node on the neck, 0 = not a harmonic
    artificial: np.ndarray  # (O, k) bool: a fretted harmonic (frets: the pressed fret, an octave below its pitch)
    hold: np.ndarray  # (O,) cost to hold
    stretch: np.ndarray  # (O,) the widest stretch, frets at REF_FRET
    anchor: np.ndarray  # (O,) the index finger's fret, -1 = no finger used
    # per finger (O, 4):
    f_fret: np.ndarray  # 0 = not used
    f_lo: np.ndarray
    f_hi: np.ndarray
    f_touch: np.ndarray  # bool
    # per string (O, n):
    used: np.ndarray
    pitch_on: np.ndarray  # pitch played on it, -1
    fret_on: np.ndarray  # fret pressed for the note played on it (0 = open / a harmonic), -1
    finger_on: np.ndarray  # the finger holding the note played on it, -1 (open / a harmonic / none)
    press: np.ndarray  # fret the fingers press it at (also unplayed, under a barre), 0 = none
    end_on: np.ndarray  # when the note played on it stops ringing


def _step_options(
    pitches: list[int],
    voices: list[str],
    ends: list[float],
    harmonics: list[list[tuple[int, int]]],
    fretted_harmonics: list[bool],
    neck: _Neck,
    prefs: FrettingPreferences,
) -> _Options:
    n = len(neck.open)
    k = len(pitches)
    usable = neck.max_fret - neck.capo
    # per note: (string, fret on the neck, harmonic's node on the neck or 0, fretted harmonic)
    candidates: list[list[tuple[int, int, int, bool]]] = []
    for pitch, places, fretted_harmonic in zip(pitches, harmonics, fretted_harmonics):
        c = []
        for s, open_pitch in enumerate(neck.open):
            rel = pitch - open_pitch
            if 0 <= rel <= usable:
                c.append((s, 0 if rel == 0 else neck.capo + rel, 0, False))
            if fretted_harmonic and 1 <= rel - 12 <= usable:  # pressed on the neck (touched 12 above: may be past it)
                c.append((s, neck.capo + rel - 12, 0, True))
        c += [(s, 0, neck.capo + node, False) for s, node in places]
        candidates.append(c)
    out_of_range = sum(1 for c in candidates if not c)
    in_range = k - out_of_range

    tops = neck.tops(prefs.max_stretch)
    max_span = int(max(tops[p] - p for p in neck.positions)) if len(neck.positions) else 0
    order = sorted(range(k), key=lambda j: len(candidates[j]))  # fewest choices first: prunes early

    def search(max_leave: int) -> list[tuple[list[int], list[int], list[int], list[bool]]]:
        found: list[tuple[list[int], list[int], list[int], list[bool]]] = []
        strings = [-1] * k
        frets = [-1] * k
        nodes = [0] * k
        arts = [False] * k

        def go(i: int, used: int, low: int, high: int, left: int) -> None:
            if i == k:
                found.append((strings.copy(), frets.copy(), nodes.copy(), arts.copy()))
                return
            j = order[i]
            for s, f, h, a in candidates[j]:
                if used >> s & 1:
                    continue
                at = f or h  # where the hand has to be (0: anywhere)
                lo, hi = (min(low, at), max(high, at)) if at > 0 else (low, high)
                if at > 0 and hi - lo > max_span:
                    continue
                strings[j], frets[j], nodes[j], arts[j] = s, f, h, a
                go(i + 1, used | 1 << s, lo, hi, left)
            if left < max_leave:
                strings[j], frets[j], nodes[j], arts[j] = -1, -1, 0, False
                go(i + 1, used, low, high, left + 1)
            strings[j], frets[j], nodes[j], arts[j] = -1, -1, 0, False

        go(0, 0, 10**6, -1, 0)
        return found

    def fingered(assignments: list) -> list[tuple]:
        out = []
        for strings, frets, nodes, arts in assignments:
            press = tuple(sorted((s, f) for s, f in zip(strings, frets) if s >= 0 and f > 0))
            touch = tuple(sorted((s, h) for s, h in zip(strings, nodes) if s >= 0 and h > 0))
            opens = tuple(sorted(s for s, f, h in zip(strings, frets, nodes) if s >= 0 and f == 0 and h == 0))
            ways = _fingerings(press, touch, opens, neck, prefs.max_stretch)
            if ways:
                out.append((strings, frets, nodes, arts, ways))
        return out

    max_leave = out_of_range + max(0, in_range - n) + (1 if in_range >= 3 else 0)
    assignments = fingered(search(max_leave))
    while not assignments:
        max_leave += 1  # nothing can be fingered: more notes may be left out
        assignments = fingered(search(max_leave))

    low_w = _multiplier(prefs.prefer_low)
    rows: list[tuple] = []  # (strings, frets, nodes, arts, fingering, hold)
    half = n // 2 - 1
    voices_matter = n not in BASS_STRING_COUNTS  # on a bass guitar everything is bass
    for strings, frets, nodes, arts, ways in assignments:
        left = sum(1 for s in strings if s < 0)
        base = W_LEAVE_OUT * left
        for j in range(k):
            s = strings[j]
            if voices_matter and s >= 0 and voices[j] == VOICE_BASS:
                base += W_BASS_HIGH * max(0, s - half)
            if nodes[j] > 0:
                base += W_HARMONIC_NODE.get(nodes[j] - neck.capo, W_HARMONIC_OTHER)
            elif arts[j]:
                base += W_FRETTED_HARMONIC
            elif s >= 0 and (harmonics[j] or fretted_harmonics[j]):  # marked as a harmonic, played normally
                base += W_NOT_HARMONIC
        for a in range(k):  # pitches go up; strings should too
            for b in range(a + 1, k):
                if strings[a] >= 0 and strings[b] >= 0 and strings[a] > strings[b]:
                    base += W_CROSSED
        for way in ways:
            hold = base + way.cost + W_FRETTED * low_w * way.pressing
            if way.pressing:
                hold += W_HEIGHT * low_w * (way.anchor - neck.capo - 1)
            rows.append((strings, frets, nodes, arts, way, hold))

    if len(rows) > MAX_OPTIONS:
        rows.sort(key=lambda r: r[5])
        rows = rows[:MAX_OPTIONS]
    count = len(rows)
    strings = np.array([r[0] for r in rows], dtype=np.int16).reshape(count, k)
    frets = np.array([r[1] for r in rows], dtype=np.int16).reshape(count, k)
    nodes = np.array([r[2] for r in rows], dtype=np.int16).reshape(count, k)
    artificial = np.array([r[3] for r in rows], dtype=bool).reshape(count, k)
    f_fret = np.array([r[4].fret for r in rows], dtype=np.int16)
    f_lo = np.array([r[4].lo for r in rows], dtype=np.int16)
    f_hi = np.array([r[4].hi for r in rows], dtype=np.int16)
    f_touch = np.array([r[4].touch for r in rows], dtype=bool)
    used = np.zeros((count, n), dtype=bool)
    pitch_on = np.full((count, n), -1, dtype=np.int16)
    fret_on = np.full((count, n), -1, dtype=np.int16)
    end_on = np.zeros((count, n))
    rows_index = np.arange(count)
    for j in range(k):
        on = strings[:, j] >= 0
        s = strings[on, j]
        r = rows_index[on]
        used[r, s] = True
        pitch_on[r, s] = pitches[j]
        fret_on[r, s] = frets[on, j]
        end_on[r, s] = ends[j]
    # what the fingers press, and which finger holds each pressed note
    string_ix = np.arange(n)
    covers = (
        (f_fret[:, :, None] > 0)
        & ~f_touch[:, :, None]
        & (f_lo[:, :, None] <= string_ix)
        & (string_ix <= f_hi[:, :, None])
    )  # (O, 4, n)
    press = np.where(covers, f_fret[:, :, None], 0).max(axis=1).astype(np.int16)
    holds = covers & (f_fret[:, :, None] == fret_on[:, None, :]) & (fret_on[:, None, :] > 0)
    finger_on = np.where(holds.any(axis=1), holds.argmax(axis=1), -1).astype(np.int16)
    return _Options(
        strings=strings,
        frets=frets,
        nodes=nodes,
        artificial=artificial,
        hold=np.array([r[5] for r in rows]),
        stretch=np.array([r[4].stretch for r in rows]),
        anchor=np.array([r[4].anchor for r in rows], dtype=np.int16),
        f_fret=f_fret,
        f_lo=f_lo,
        f_hi=f_hi,
        f_touch=f_touch,
        used=used,
        pitch_on=pitch_on,
        fret_on=fret_on,
        finger_on=finger_on,
        press=press,
        end_on=end_on,
    )


@dataclass
class _Change:
    """What going from each of U hand states to each of O options does."""

    cost: np.ndarray  # (U, O) the fingers' and the hand's changes (x avoid_moving and the time factor)
    keep: np.ndarray  # (U, O, 4) bool: a finger the option doesn't use stays down
    anchor: np.ndarray  # (U, O) where the hand is afterwards
    barre_lift: np.ndarray  # (U, O) bool: an open string played under the barre held before


def _changes(
    fret: np.ndarray, lo: np.ndarray, hi: np.ndarray, anchor: np.ndarray, opts: _Options, neck: _Neck,
    limits: np.ndarray,
) -> _Change:
    """fret / lo / hi (U, 4): the fingers of each state (fret 0 = lifted), anchor (U,) the hand (-1 = not yet)."""
    n = len(neck.open)
    string_ix = np.arange(n)
    cost = np.zeros((len(fret), len(opts.hold)))
    keep = np.zeros((len(fret), len(opts.hold), FINGERS), dtype=bool)
    new_on_all = opts.f_fret > 0  # (O, 4)
    for c in range(FINGERS):
        of, ol, oh = fret[:, c, None], lo[:, c, None], hi[:, c, None]  # (U, 1)
        nf, nl, nh = opts.f_fret[None, :, c], opts.f_lo[None, :, c], opts.f_hi[None, :, c]  # (1, O)
        old_on, new_on = of > 0, nf > 0
        both = old_on & new_on
        overlap = both & (ol <= nh) & (nl <= oh)
        same = overlap & (of == nf) & (ol == nl) & (oh == nh)
        regrip = overlap & (of == nf) & ~same
        slide = overlap & (of != nf)
        move = both & ~overlap
        gap = np.maximum(0, np.maximum(nl - oh, ol - nh))
        cost += (
            W_REGRIP * regrip
            + W_SLIDE * np.abs(of - nf) * slide
            + (W_MOVE + W_MOVE_DIST * (np.abs(of - nf) + gap)) * move
            + W_PLACE * (~old_on & new_on)
        )
        # a finger the option doesn't use stays down if it fits with it: nothing played on its strings at or
        # below its fret, the option's fingers in order around it and within reach of it
        covers = (string_ix >= lo[:, c, None]) & (string_ix <= hi[:, c, None]) & (fret[:, c, None] > 0)  # (U, n)
        clash = (covers[:, None, :] & opts.used[None, :, :] & (opts.fret_on[None, :, :] <= of[:, :, None])).any(axis=2)
        fits = old_on & ~new_on & ~clash
        for d in range(FINGERS):
            if d == c:
                continue
            on = new_on_all[None, :, d]
            df = opts.f_fret[None, :, d]
            in_order = (df <= of) if d < c else (df >= of)
            low, high = np.minimum(df, of), np.maximum(df, of)
            reach = neck.excess(low, high, abs(d - c)) <= limits[c, d] + 1e-6
            fits &= ~on | (in_order & reach)
        keep[:, :, c] = fits
    # where the hand is afterwards: from every finger down or touching (the option's + the ones staying)
    fret_after = np.where(new_on_all[None, :, :], opts.f_fret[None, :, :], np.where(keep, fret[:, None, :], 0))
    at = np.where(fret_after > 0, fret_after - np.arange(FINGERS), 10**4).min(axis=2)
    after = np.where(at < 10**4, np.maximum(at, neck.capo + 1), anchor[:, None])
    moved = (anchor[:, None] >= 0) & (after != anchor[:, None])
    cost += (W_SHIFT + W_HAND * np.abs(after - anchor[:, None])) * moved
    # an open string (or a harmonic) played under the barre held before
    barred = (fret[:, 0] > 0) & (hi[:, 0] > lo[:, 0])
    under = barred[:, None] & (string_ix >= lo[:, 0, None]) & (string_ix <= hi[:, 0, None])  # (U, n)
    opened = opts.used & (opts.fret_on == 0)  # (O, n)
    barre_lift = (under[:, None, :] & opened[None, :, :]).any(axis=2)
    return _Change(cost, keep, after.astype(np.int16), barre_lift)


def _legato(
    index: int, steps: list[list[int]], notes: list[NoteIn], time: float, prev_time: float,
    prefs: FrettingPreferences, prev: _Options, prev_kept: np.ndarray, opts: _Options, keep: np.ndarray,
    s_fret: np.ndarray, s_lo: np.ndarray, s_hi: np.ndarray, ring_end: np.ndarray, ring_finger: np.ndarray,
) -> np.ndarray:
    """(A, O): how each option's notes can be reached from each kept state's (0 = picked, 1 hammer-on,
    2 pull-off, 3 slide). Only when the step starts at most LEGATO_SEC x use_legato after the one before.
    - hammer-on / pull-off: a single note after a single note of the same voice on the same string, the
      first still ringing, neither a harmonic. Hammer-on (up): the first note open or its finger staying
      down, another finger lands on the second. Pull-off (down): the second open or its finger already there.
    - slide: a shape of 2+ fretted notes moving along the neck: the same strings, each with the same finger,
      all still ringing, every note shifted the same way by 1..LEGATO_SLIDE frets, the gaps between them
      changing by at most SLIDE_RESHAPE."""
    count = len(opts.hold)
    out = np.zeros((len(prev_kept), count), dtype=np.int8)
    use = _multiplier(prefs.use_legato)
    members, before = steps[index], steps[index - 1]
    if use <= 0 or time - prev_time > LEGATO_SEC * use:
        return out
    rows = np.arange(len(prev_kept))
    if len(members) == 1 and len(before) == 1:
        if notes[members[0]].voice == notes[before[0]].voice:
            _hammer_pull(out, rows, time, prev, prev_kept, opts, keep, s_fret, s_lo, s_hi, ring_end, ring_finger)
    elif len(members) == len(before) >= 2:
        _shape_slide(out, rows, time, prev, prev_kept, opts, len(members), ring_end, ring_finger)
    return out


def _hammer_pull(
    out: np.ndarray, rows: np.ndarray, time: float, prev: _Options, prev_kept: np.ndarray, opts: _Options,
    keep: np.ndarray, s_fret: np.ndarray, s_lo: np.ndarray, s_hi: np.ndarray, ring_end: np.ndarray,
    ring_finger: np.ndarray,
) -> None:
    """Fills out (A, O) with 1 (hammer-on) / 2 (pull-off) for one note after one note (see _legato)."""
    count = len(opts.hold)
    ps, pf = prev.strings[prev_kept, 0], prev.frets[prev_kept, 0]  # (A,)
    p_ok = (ps >= 0) & (prev.nodes[prev_kept, 0] == 0) & ~prev.artificial[prev_kept, 0]
    p_ok &= ring_end[rows, np.maximum(ps, 0)] >= time - LEGATO_GAP
    cs, cf = opts.strings[:, 0], opts.frets[:, 0]  # (O,)
    c_ok = (cs >= 0) & (opts.nodes[:, 0] == 0) & ~opts.artificial[:, 0]
    same = p_ok[:, None] & c_ok[None, :] & (ps[:, None] == cs[None, :]) & (pf[:, None] != cf[None, :])
    if not same.any():
        return
    hp = ring_finger[rows, np.maximum(ps, 0)]  # (A,) the finger on the first note, -1 open
    hn = opts.finger_on[np.arange(count), np.maximum(cs, 0)]  # (O,) the finger on the second, -1 open
    hp_c, hn_c = np.maximum(hp, 0), np.maximum(hn, 0)
    stays = keep[rows[:, None], np.arange(count)[None, :], hp_c[:, None]]  # (A, O)
    hammer = same & (cf[None, :] > pf[:, None]) & ((hp < 0)[:, None] | ((hn[None, :] != hp[:, None]) & stays))
    there = (s_fret[:, hn_c] == cf[None, :]) & (s_lo[:, hn_c] <= cs[None, :]) & (cs[None, :] <= s_hi[:, hn_c])
    pull = same & (cf[None, :] < pf[:, None]) & ((cf == 0)[None, :] | ((hn >= 0)[None, :] & there))
    out[pull] = 2
    out[hammer] = 1


def _shape_slide(
    out: np.ndarray, rows: np.ndarray, time: float, prev: _Options, prev_kept: np.ndarray, opts: _Options,
    size: int, ring_end: np.ndarray, ring_finger: np.ndarray,
) -> None:
    """Fills out (A, O) with 3 where the whole shape slides (see _legato)."""
    count = len(opts.hold)
    ok = np.ones((len(prev_kept), count), dtype=bool)
    d_min = np.full((len(prev_kept), count), 10**6)
    d_max = np.full((len(prev_kept), count), -(10**6))
    for j in range(size):
        cs, cf = opts.strings[:, j], opts.frets[:, j]  # (O,)
        ok &= ((cs >= 0) & (cf > 0) & (opts.nodes[:, j] == 0) & ~opts.artificial[:, j])[None, :]
        matched = np.zeros_like(ok)
        pf_on = np.zeros(ok.shape, dtype=np.int32)  # the earlier note's fret on this note's string
        for a in range(size):
            ps, pf = prev.strings[prev_kept, a], prev.frets[prev_kept, a]  # (A,)
            p_ok = (ps >= 0) & (pf > 0) & (prev.nodes[prev_kept, a] == 0) & ~prev.artificial[prev_kept, a]
            p_ok &= ring_end[rows, np.maximum(ps, 0)] >= time - LEGATO_GAP
            hit = p_ok[:, None] & (ps[:, None] == cs[None, :])
            matched |= hit
            pf_on = np.where(hit, pf[:, None], pf_on)
        hp = ring_finger[rows[:, None], np.maximum(cs, 0)[None, :]]  # (A, O): the finger on the earlier note
        hn = opts.finger_on[np.arange(count), np.maximum(cs, 0)]  # (O,): the finger on this one
        ok &= matched & (hp >= 0) & (hp == hn[None, :])
        d = cf[None, :].astype(np.int32) - pf_on
        d_min = np.minimum(d_min, d)
        d_max = np.maximum(d_max, d)
    one_way = ((d_min > 0) | (d_max < 0)) & (np.maximum(np.abs(d_min), np.abs(d_max)) <= LEGATO_SLIDE)
    out[ok & one_way & (d_max - d_min <= SLIDE_RESHAPE)] = 3


def _shown(fret: np.ndarray, lo: np.ndarray, hi: np.ndarray, n: int, capo: int) -> tuple[list, list, list, list]:
    """A hand as the fretboard shows it (strings 1 = highest, frets from the capo): (barre [fret, 1, last
    string] or [], partial barres [[fret, from, to], ...], held [[string, fret], ...], fingers [[finger,
    fret, from, to], ...])."""
    barre: list[int] = []
    partials: list[list[int]] = []
    fingers: list[list[int]] = []
    pressed = [0] * n
    for c in range(FINGERS):
        f = int(fret[c])
        if f <= 0:
            continue
        a, b = int(lo[c]), int(hi[c])
        fingers.append([c + 1, f - capo, n - b, n - a])
        for s in range(a, b + 1):
            pressed[s] = max(pressed[s], f)
        if b > a:
            if c == 0 and b == n - 1:
                barre = [f - capo, 1, n - a]
            else:
                partials.append([f - capo, n - b, n - a])
    held = [[n - s, pressed[s] - capo] for s in range(n) if pressed[s] > 0]
    return barre, partials, held, fingers


def fret_notes(
    notes: list[NoteIn],
    open_pitches: list[int],
    capo: int,
    max_fret: int,
    preferences: dict[str | None, FrettingPreferences],
) -> FretResult:
    """Strings and frets for the notes. open_pitches: low -> high, with the capo; preferences: per region
    (a missing region = defaults). Notes in a step use the preferences of its first note's region."""
    neck = _Neck(open_pitches, capo, max_fret)
    n = len(open_pitches)
    default = FrettingPreferences()

    # ----- steps -----
    groups: dict[Hashable, list[int]] = {}
    for i, note in enumerate(notes):
        groups.setdefault(note.step, []).append(i)
    steps = [sorted(groups[key], key=lambda i: notes[i].pitch) for key in sorted(groups)]
    if not steps:
        return FretResult([], [])

    # ----- pass 1 + 2: options and the forward search -----
    options: list[_Options] = []
    kept: list[np.ndarray] = []  # per step: the option of each kept state
    back: list[np.ndarray] = []  # per step: per kept state, the index (in the step before's kept) it came from
    hands: list[tuple[np.ndarray, ...]] = []  # per step: the kept states' (fret, lo, hi, anchor)
    legatos: list[np.ndarray] = []  # per step: per kept state, how its note was reached (0 picked, LEGATO_MARKS)
    total = np.zeros(0)
    # the kept states (A of them): the fingers (A, 4), the hand (A,), per string what rings (A, n)
    s_fret = s_lo = s_hi = np.zeros((0, FINGERS), dtype=np.int16)
    s_anchor = np.zeros(0, dtype=np.int16)
    ring_end = np.zeros((0, n))
    ring_pitch = ring_fret = ring_finger = np.zeros((0, n), dtype=np.int16)
    prev: _Options | None = None
    prev_time = 0.0
    rows_n = np.arange(n)
    for index, members in enumerate(steps):
        prefs = preferences.get(notes[members[0]].region) or default
        time = notes[members[0]].start_sec
        opts = _step_options(
            [notes[i].pitch for i in members],
            [notes[i].voice for i in members],
            [notes[i].end_sec for i in members],
            [notes[i].harmonics for i in members],
            [notes[i].fretted_harmonic for i in members],
            neck,
            prefs,
        )
        count = len(opts.hold)
        if prev is None:
            cost = opts.hold.copy()
            came_from = np.zeros(count, dtype=int)
            keep_new = np.zeros((count, FINGERS), dtype=bool)
            anchor_new = opts.anchor.astype(np.int16)
            rings_cut = np.zeros((count, n), dtype=bool)
            legato_new = np.zeros(count, dtype=np.int8)
        else:
            states, state_of = np.unique(
                np.concatenate([s_fret, s_lo, s_hi, s_anchor[:, None]], axis=1), axis=0, return_inverse=True
            )
            state_of = state_of.reshape(-1)
            change = _changes(
                states[:, :FINGERS], states[:, FINGERS : 2 * FINGERS], states[:, 2 * FINGERS : 3 * FINGERS],
                states[:, 3 * FINGERS], opts, neck, neck.limits(prefs.max_stretch),
            )
            dt = max(time - prev_time, 0.0)
            factor = _multiplier(prefs.avoid_moving) * (1 + FAST_SEC / (dt + MOVE_TIME_PAD))
            per_state = factor * change.cost + W_BARRE_LIFT * change.barre_lift  # (U, O)
            # notes still ringing that are cut: played again (another pitch), their finger gone, pressed
            active = (ring_end > time + RING_EPS) & (ring_fret >= 0)  # (A, n)
            used = opts.used[None, :, :]
            again = active[:, None, :] & used & (ring_pitch[:, None, :] != opts.pitch_on[None, :, :])
            holder = np.maximum(ring_finger, 0)  # (A, n)
            keep_a = change.keep[state_of]  # (A, O, 4)
            stays = np.take_along_axis(keep_a, np.broadcast_to(holder[:, None, :], (len(total), count, n)), axis=2)
            opt_f = opts.f_fret[:, holder].transpose(1, 0, 2)  # (A, O, n): the holder finger in the option
            opt_lo = opts.f_lo[:, holder].transpose(1, 0, 2)
            opt_hi = opts.f_hi[:, holder].transpose(1, 0, 2)
            opt_touch = opts.f_touch[:, holder].transpose(1, 0, 2)
            re_held = (opt_f == ring_fret[:, None, :]) & (opt_lo <= rows_n) & (rows_n <= opt_hi) & ~opt_touch
            fretted_ring = (active & (ring_fret > 0))[:, None, :]
            lost = fretted_ring & ~used & ~(stays | re_held)
            muted = (active & (ring_fret == 0))[:, None, :] & ~used & (opts.press[None, :, :] > 0)
            cut = (again | lost | muted).sum(axis=2)
            trans = per_state[state_of] + W_CUT * _multiplier(prefs.let_ring) * cut
            # a pitch still ringing on another string played again (doubled instead of played on its string)
            for other in range(n):
                ring_on = np.where(active[:, other], ring_pitch[:, other], -2)  # (A,)
                same = opts.used[None, :, :] & (opts.pitch_on[None, :, :] == ring_on[:, None, None])
                same[:, :, other] = False
                trans = trans + W_OTHER_STRING * same.sum(axis=2)
            # the same pitch as the step before on another string
            prev_strings = prev.strings[kept[-1]]
            for b_j, i in enumerate(members):
                for a_j, i_prev in enumerate(steps[index - 1]):
                    if notes[i_prev].pitch == notes[i].pitch:
                        sa, sb = prev_strings[:, a_j], opts.strings[:, b_j]
                        trans = trans + W_OTHER_STRING * (
                            (sa[:, None] != sb[None, :]) & (sa[:, None] >= 0) & (sb[None, :] >= 0)
                        )
            legato = _legato(index, steps, notes, time, prev_time, prefs, prev, kept[-1], opts, keep_a,
                             s_fret, s_lo, s_hi, ring_end, ring_finger)  # (A, O)
            trans = trans - W_LEGATO * _multiplier(prefs.use_legato) * (legato > 0)
            full = total[:, None] + trans  # (A, O)
            came_from = np.argmin(full, axis=0)
            cols = np.arange(count)
            legato_new = legato[came_from, cols]
            cost = full[came_from, cols] + opts.hold
            src_state = state_of[came_from]
            keep_new = change.keep[src_state, cols]
            anchor_new = change.anchor[src_state, cols]
            rings_cut = (lost | muted)[came_from, cols]  # (O, n): for the state afterwards

        # keep the cheapest BEAM + the cheapest few per hand position
        order = np.argsort(cost, kind="stable")
        chosen: list[int] = []
        per_position: dict[int, int] = {}
        for rank, o in enumerate(order):
            if not np.isfinite(cost[o]):
                break
            a = int(anchor_new[o])
            seen = per_position.get(a, 0)
            if rank < BEAM or seen < PER_POSITION:
                chosen.append(int(o))
            per_position[a] = seen + 1
        sel = np.array(chosen, dtype=int)
        src = came_from[sel]

        # the states afterwards: the option's fingers (not the ones touching harmonics: they come up) + the
        # ones staying down
        on = (opts.f_fret[sel] > 0) & ~opts.f_touch[sel]
        kp = keep_new[sel] if prev is not None else np.zeros((len(sel), FINGERS), dtype=bool)
        if prev is None:
            s_fret, s_lo, s_hi = (np.zeros((len(sel), FINGERS), dtype=np.int16) for _ in range(3))
            ring_end = np.zeros((len(sel), n))
            ring_pitch = np.full((len(sel), n), -1, dtype=np.int16)
            ring_fret = np.full((len(sel), n), -1, dtype=np.int16)
            ring_finger = np.full((len(sel), n), -1, dtype=np.int16)
        else:
            s_fret, s_lo, s_hi = s_fret[src], s_lo[src], s_hi[src]
            ring_end, ring_pitch = ring_end[src], ring_pitch[src]
            ring_fret = np.where(rings_cut[sel], -1, ring_fret[src]).astype(np.int16)
            ring_finger = ring_finger[src]
        s_fret = np.where(on, opts.f_fret[sel], np.where(kp, s_fret, 0)).astype(np.int16)
        s_lo = np.where(on, opts.f_lo[sel], np.where(kp, s_lo, 0)).astype(np.int16)
        s_hi = np.where(on, opts.f_hi[sel], np.where(kp, s_hi, 0)).astype(np.int16)
        s_anchor = anchor_new[sel].astype(np.int16)
        played = opts.used[sel]
        ring_end = np.where(played, opts.end_on[sel], ring_end)
        ring_pitch = np.where(played, opts.pitch_on[sel], ring_pitch).astype(np.int16)
        ring_fret = np.where(played, opts.fret_on[sel], ring_fret).astype(np.int16)
        ring_finger = np.where(played, opts.finger_on[sel], ring_finger).astype(np.int16)
        total = cost[sel]
        kept.append(sel)
        back.append(src)
        hands.append((s_fret, s_lo, s_hi, s_anchor))
        legatos.append(legato_new[sel])
        options.append(opts)
        prev = opts
        prev_time = time

    # ----- pass 3: back from the cheapest last state -----
    chosen_k = [0] * len(steps)  # the index among the step's kept states
    k_index = int(np.argmin(total))
    for index in range(len(steps) - 1, -1, -1):
        chosen_k[index] = k_index
        k_index = int(back[index][k_index])
    chosen_o = [int(kept[i][chosen_k[i]]) for i in range(len(steps))]
    path = [tuple(a[chosen_k[i]] for a in hands[i]) for i in range(len(steps))]  # (fret, lo, hi, anchor)

    # the hand of each step for the fretboard: a stretch of steps where it only grows (the same place, every
    # finger down stays, no string played open in the stretch gets pressed) is shown whole from its first
    # step (the hand grips it before playing it)
    def pressed(fret: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
        on = np.zeros(n, dtype=bool)
        for c in range(FINGERS):
            if fret[c] > 0:
                on[lo[c] : hi[c] + 1] = True
        return on

    shown = list(range(len(steps)))  # per step: the step whose hand is shown
    first = 0
    o0 = chosen_o[0]
    opened = options[0].used[o0] & (options[0].fret_on[o0] == 0)
    for i in range(1, len(steps) + 1):
        if i < len(steps):
            (fa, la, ha, aa), (fb, lb, hb, ab) = path[i - 1], path[i]
            o_i = chosen_o[i]
            open_now = options[i].used[o_i] & (options[i].fret_on[o_i] == 0)
            grows = aa == ab and bool(np.all((fa == 0) | ((fb == fa) & (lb == la) & (hb == ha))))
            if grows and not (opened & pressed(fb, lb, hb)).any():
                opened = opened | open_now
                continue
            opened = open_now
        for j in range(first, i):
            shown[j] = i - 1
        first = i

    out_notes = [NoteOut(0, -1) for _ in notes]
    out_steps: list[StepOut] = []
    last_position = None
    last_time = 0.0
    for index, members in enumerate(steps):
        opts, o = options[index], chosen_o[index]
        time = notes[members[0]].start_sec
        fret, lo, hi, anchor = path[index]
        barre, partials, held, fingers = _shown(*path[shown[index]][:3], n, capo)
        for j, i in enumerate(members):
            s, f, h = int(opts.strings[o, j]), int(opts.frets[o, j]), int(opts.nodes[o, j])
            if s < 0:
                in_range = any(0 <= notes[i].pitch - p <= max_fret - capo for p in open_pitches)
                out_notes[i] = NoteOut(0, -1, LEFT_OUT_FIT if in_range else LEFT_OUT_RANGE)
            elif h > 0:
                out_notes[i] = NoteOut(n - s, h - capo, harmonic=True)
            else:
                out_notes[i] = NoteOut(
                    n - s,
                    0 if f == 0 else f - capo,
                    artificial=bool(opts.artificial[o, j]),
                    legato=LEGATO_MARKS.get(int(legatos[index][chosen_k[index]])),
                )
        touched = opts.f_fret[o][opts.f_touch[o]]
        position = int(anchor) if anchor >= 0 else capo + 1
        highest = max([int(x) for x in fret] + [int(x) for x in touched] + [position + COMFORT_FRETS])
        hard = False
        if last_position is not None and anchor >= 0:
            d = abs(position - last_position)
            hard = d >= HARD_JUMP_FRETS and d / max(time - last_time, 1e-3) > HARD_JUMP_SPEED
        out_steps.append(
            StepOut(
                first_note=members[0],
                position=position - capo,
                reach=min(highest, max_fret) - capo,
                fretted=bool((fret > 0).any() or len(touched)),
                big_stretch=bool(opts.stretch[o] > BIG_STRETCH),
                hard_jump=hard,
                barre=barre,
                partials=partials,
                held=held,
                fingers=fingers,
            )
        )
        if anchor >= 0:
            last_position, last_time = position, time
    return FretResult(out_notes, out_steps)
