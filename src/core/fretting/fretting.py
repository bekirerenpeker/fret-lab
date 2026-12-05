"""Giving every note a string and a fret: one search over the whole piece (see FRETTING_PLAN.md, section 5).

Pass 1, per step (a spot where notes start): every way to put its notes on different strings, combined with
every hand position that reaches them, each with what it costs to hold (stretch, fretted notes, height,
bass on high strings, ...). Pass 2, forward: for each option, the cheapest total from any option of the step
before (moving the hand, cutting notes that still ring, ...) and where it came from; only the best BEAM
options of each step are kept. Pass 3: from the cheapest last option back -> every step's choice.

Internally strings count from the lowest (0) and frets are on the neck (not from the capo; 0 = open).
"""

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

# ----- search -----
BEAM = 200  # options kept per step
MAX_OPTIONS = 600  # options per step going into the search (the cheapest to hold)

# ----- holding costs (per step) -----
W_LEAVE_OUT = 40.0  # per note left out
W_STRETCH = 1.5  # per fret (at REF_FRET) the hand is wider than one finger per fret
W_BARRE = 0.3  # several strings on the lowest fret (the index finger across)
W_PARTIAL_BARRE = 0.6  # per finger across adjacent strings on a higher fret
W_FRETTED = 0.4  # per finger pressing (a barre = one; x prefer_low): open strings are easier
W_HEIGHT = 0.12  # per fret the hand is above the first one (x prefer_low)
W_BASS_HIGH = 1.0  # per string a bass note is above the lower half of the strings (guitars only)
W_CROSSED = 1.5  # per pair of notes on strings in the other order than their pitches
W_NOT_HARMONIC = 30.0  # a note marked as a natural harmonic, played as a normal note (< W_LEAVE_OUT)
W_HARMONIC_OTHER = 4.0  # a harmonic at a node not in W_HARMONIC_NODE (19, 24, 4, 9, 16: only when nothing else works)
W_HARMONIC_NODE = {12: 0.2, 7: 0.5, 5: 0.7}  # a harmonic at this node (from the capo)
W_FRETTED_HARMONIC = 30.0  # a fretted (artificial) harmonic: only where nothing else plays the note (< W_LEAVE_OUT)

# ----- moving costs (between steps) -----
W_SHIFT = 1.0  # any move of the hand (x avoid_moving)
W_MOVE = 0.3  # per fret moved (x avoid_moving)
W_FAST = 0.12  # per fret moved / second there is for it (x avoid_moving)
MOVE_TIME_PAD = 0.05  # seconds added to the time there is (no dividing by ~0)
W_CUT = 2.5  # per note that should still ring and is cut (x let_ring)
W_OTHER_STRING = 0.8  # the same pitch as the step before, on another string
W_PLACE = 0.5  # per finger put down while the fingers already down stay (the shape changes)
W_LIFT = 1.5  # an open string under the index finger's barre: the barre has to come up for it
W_IDLE = 0.05  # per step, per finger kept down whose note no longer rings and isn't played (kept for later)
RING_EPS = 0.02  # seconds: a note ending this close to the next step doesn't count as cut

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


@dataclass
class StepOut:
    first_note: int  # index of the step's first note (in the order the notes were given)
    position: int  # index finger's fret, from the capo
    reach: int  # highest fret covered, from the capo
    fretted: bool
    big_stretch: bool
    hard_jump: bool  # the move here from the step before
    # the shape the hand holds here, whole from the first step of its stretch (strings 1 = highest, frets from
    # the capo), for the fretboard:
    barre: list[int]  # [fret, 1, last string]: the index finger from the highest string down; [] = none
    partials: list[list[int]]  # [[fret, from string, to string], ...]: another finger across adjacent strings
    held: list[list[int]]  # [[string, fret], ...]: every string the shape presses (the barre's too)


@dataclass
class FretResult:
    notes: list[NoteOut]  # one per input note, same order
    steps: list[StepOut]


def _multiplier(value: float) -> float:
    """A 0-100 preference -> a weight factor (50 = 1)."""
    return max(0.0, value) / 50


class _Neck:
    """Frets of the instrument and how far the hand reaches at each position (real fret spacing)."""

    def __init__(self, open_pitches: list[int], capo: int, max_fret: int) -> None:
        self.open = open_pitches  # with the capo
        self.capo = capo
        self.max_fret = max_fret
        self.positions = np.arange(capo + 1, max_fret + 1)
        self._tops: dict[float, np.ndarray] = {}

    @staticmethod
    def span(low: np.ndarray | float, high: np.ndarray | float) -> np.ndarray:
        """How wide the hand is from fret low to fret high, as frets at REF_FRET (wire positions)."""
        width = 2.0 ** (-np.asarray(low) / 12) - 2.0 ** (-np.asarray(high) / 12)
        rest = np.maximum(2.0 ** (-REF_FRET / 12) - width, 1e-9)
        return -12 * np.log2(rest) - REF_FRET

    def tops(self, max_stretch: float) -> np.ndarray:
        """For each fret p (index 0..max_fret): the highest fret reached with the index finger at p."""
        if max_stretch not in self._tops:
            width = 2.0 ** (-REF_FRET / 12) - 2.0 ** (-(REF_FRET + max_stretch) / 12)
            frets = np.arange(self.max_fret + 1, dtype=float)
            rest = 2.0 ** (-frets / 12) - width
            top = np.where(rest > 0, -12 * np.log2(np.maximum(rest, 1e-9)), np.inf)
            self._tops[max_stretch] = np.minimum(np.floor(top + 1e-6), self.max_fret).astype(int)
        return self._tops[max_stretch]


@dataclass
class _Options:
    """A step's options (O of them, k notes): arrays, one row per option."""

    strings: np.ndarray  # (O, k) string of each note, -1 = left out
    frets: np.ndarray  # (O, k) fret on the neck, 0 = open (a harmonic too: it presses nothing), -1 = left out
    nodes: np.ndarray  # (O, k) a harmonic's node on the neck, 0 = not a harmonic
    artificial: np.ndarray  # (O, k) bool: a fretted harmonic (frets: the pressed fret, an octave below its pitch)
    position: np.ndarray  # (O,)
    top: np.ndarray  # (O,)
    hold: np.ndarray  # (O,) cost to hold
    stretch: np.ndarray  # (O,) how much wider than one finger per fret, frets at REF_FRET
    fretted: np.ndarray  # (O,) bool
    # per string (O, n):
    used: np.ndarray
    pitch_on: np.ndarray  # pitch played on it, -1
    fret_on: np.ndarray  # fret played on it, -1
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

    max_leave = out_of_range + max(0, in_range - n) + (1 if in_range >= 3 else 0)
    assignments = search(max_leave)
    while not any(_fits(s, f, h, tops, neck) for s, f, h, _ in assignments):
        max_leave += 1  # nothing fits the hand: more notes may be left out
        assignments = search(max_leave)

    low_w = _multiplier(prefs.prefer_low)
    rows = []  # (strings, frets, nodes, artificial, position, top, hold, stretch, fretted)
    half = n // 2 - 1
    voices_matter = n not in BASS_STRING_COUNTS  # on a bass guitar everything is bass
    for strings, frets, nodes, arts in assignments:
        fretted = [f for f in frets if f > 0]
        reach = fretted + [h for h in nodes if h > 0]  # a harmonic needs the hand at its node, pressing nothing
        left = sum(1 for s in strings if s < 0)
        base = W_LEAVE_OUT * left
        for j in range(k):
            s = strings[j]
            if voices_matter and s >= 0 and voices[j] == VOICE_BASS:
                base += W_BASS_HIGH * max(0, s - half)
            if nodes[j] > 0:
                base += W_HARMONIC_NODE.get(nodes[j] - neck.capo, W_HARMONIC_OTHER)
            elif s >= 0 and harmonics[j]:
                base += W_NOT_HARMONIC
            if arts[j]:
                base += W_FRETTED_HARMONIC
        for a in range(k):  # pitches go up; strings should too
            for b in range(a + 1, k):
                if strings[a] >= 0 and strings[b] >= 0 and strings[a] > strings[b]:
                    base += W_CROSSED
        if not reach:
            for p in neck.positions:
                rows.append((strings, frets, nodes, arts, int(p), int(tops[p]), base, 0.0, False))
            continue
        lo, hi = min(reach), max(reach)
        fret_lo = min(fretted) if fretted else -1
        at_low = sum(1 for f in fretted if f == fret_lo)
        barre = _fingers(strings, frets, index_on_lowest=True)  # hand at the lowest fret
        lower = _fingers(strings, frets, index_on_lowest=False)  # hand lower: index finger idle
        if barre[0] > FINGERS and lower[0] > FINGERS - 1:
            continue
        for p in range(max(neck.capo + 1, hi - max_span), lo + 1):
            if tops[p] < hi:
                continue
            if p == fret_lo:
                if barre[0] > FINGERS:
                    continue
                extra = (W_BARRE if at_low >= 2 else 0.0) + W_PARTIAL_BARRE * barre[1]
                extra += W_FRETTED * low_w * barre[0]
            else:
                if lower[0] > FINGERS - 1:
                    continue
                extra = W_PARTIAL_BARRE * lower[1] + W_FRETTED * low_w * lower[0]
            stretch = max(0.0, float(_Neck.span(p, hi) - _Neck.span(p, p + COMFORT_FRETS)))
            hold = base + extra + W_STRETCH * stretch + W_HEIGHT * low_w * (p - neck.capo - 1)
            rows.append((strings, frets, nodes, arts, p, int(tops[p]), hold, stretch, True))

    if len(rows) > MAX_OPTIONS:
        rows.sort(key=lambda r: r[6])
        rows = rows[:MAX_OPTIONS]
    count = len(rows)
    strings = np.array([r[0] for r in rows], dtype=np.int16).reshape(count, k)
    frets = np.array([r[1] for r in rows], dtype=np.int16).reshape(count, k)
    nodes = np.array([r[2] for r in rows], dtype=np.int16).reshape(count, k)
    artificial = np.array([r[3] for r in rows], dtype=bool).reshape(count, k)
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
    return _Options(
        strings=strings,
        frets=frets,
        nodes=nodes,
        artificial=artificial,
        position=np.array([r[4] for r in rows]),
        top=np.array([r[5] for r in rows]),
        hold=np.array([r[6] for r in rows]),
        stretch=np.array([r[7] for r in rows]),
        fretted=np.array([r[8] for r in rows], dtype=bool),
        used=used,
        pitch_on=pitch_on,
        fret_on=fret_on,
        end_on=end_on,
    )


def _fingers(strings: list[int], frets: list[int], index_on_lowest: bool) -> tuple[int, int]:
    """(fingers needed for the fretted notes, fingers lying across adjacent strings).

    Notes on adjacent strings on the same fret can share one finger (a partial barre, as in the A shape).
    index_on_lowest: the hand is at the lowest fret, so the index finger is there: with 2+ notes on it, it
    barres from the highest string down to the lowest of them (one finger), unless a string in that range is
    played open; else it is one of the fingers. Otherwise the index finger is idle (the hand is lower).
    """
    by_fret: dict[int, list[int]] = {}
    opens = [s for s, f in zip(strings, frets) if s >= 0 and f == 0]
    for s, f in zip(strings, frets):
        if s >= 0 and f > 0:
            by_fret.setdefault(f, []).append(s)
    if not by_fret:
        return 0, 0
    lo = min(by_fret)
    fingers = partial = 0
    for f, on in by_fret.items():
        on.sort()
        if index_on_lowest and f == lo and len(on) >= 2 and not any(s >= on[0] for s in opens):
            fingers += 1  # the barre
            continue
        fingers += 1 + sum(1 for a, b in zip(on, on[1:]) if b != a + 1)
        partial += any(b == a + 1 for a, b in zip(on, on[1:]))
    return fingers, partial


def _fits(strings: list[int], frets: list[int], nodes: list[int], tops: np.ndarray, neck: _Neck) -> bool:
    """Some hand position reaches all fretted notes and harmonics' nodes with the fingers there are."""
    fretted = [f for f in frets if f > 0]
    reach = fretted + [h for h in nodes if h > 0]
    if not reach:
        return True
    lo, hi = min(reach), max(reach)
    fret_lo = min(fretted) if fretted else -1
    if fret_lo == lo and tops[lo] >= hi and _fingers(strings, frets, index_on_lowest=True)[0] <= FINGERS:
        return True
    if _fingers(strings, frets, index_on_lowest=False)[0] > FINGERS - 1:
        return False
    return any(tops[p] >= hi for p in range(neck.capo + 1, lo if fret_lo == lo else lo + 1))


def _grip(frets: np.ndarray, opens: np.ndarray, position: np.ndarray) -> tuple[np.ndarray, ...]:
    """How a shape is held (vectorized _fingers). frets (..., n) on the neck per string (lowest string first;
    <= 0 = not pressed), opens (..., n) strings played open, position (...) the index finger's fret ->
    (fingers needed, fingers there are, barre: how many strings from the highest down the index covers, 0 =
    no barre). The barre: the hand at the lowest fret with 2+ notes there and no open string in the range."""
    n = frets.shape[-1]
    strings = np.arange(n)
    pressed = frets > 0
    lo = np.where(pressed, frets, np.iinfo(np.int16).max).min(axis=-1)
    at_lo = pressed & (frets == lo[..., None])
    lowest = np.where(at_lo, strings, n).min(axis=-1)  # the lowest string on the lowest fret
    blocked = (opens & (strings >= lowest[..., None])).any(axis=-1)
    index = position == lo
    barre = index & (at_lo.sum(axis=-1) >= 2) & ~blocked
    before = np.concatenate([np.full(frets.shape[:-1] + (1,), -1, dtype=frets.dtype), frets[..., :-1]], axis=-1)
    starts = pressed & (before != frets)  # where a run of adjacent strings on one fret starts
    runs = starts.sum(axis=-1)
    runs_lo = (starts & at_lo).sum(axis=-1)
    fingers = np.where(barre, runs - runs_lo + 1, runs)
    return fingers, np.where(index, FINGERS, FINGERS - 1), np.where(barre, n - lowest, 0)


@dataclass
class _Shapes:
    """What a step does to the shape the hand holds: U shapes x O options x 2 ways (0: the fingers that fit
    stay down for later, 1: only the ones still ringing or played stay)."""

    cut_move: np.ndarray  # (U, O, 2) ringing notes the hand moves away from
    cut_release: np.ndarray  # (U, O, 2) ringing notes let go: the new notes don't fit with them
    placed: np.ndarray  # (U, O, 2) fingers put down that weren't down
    reused: np.ndarray  # (U, O, 2) fingers the new notes need that are already down (hold cost given back)
    lift: np.ndarray  # (U, O, 2) bool: an open string under the barre
    idle: np.ndarray  # (U, O, 2) fingers down whose notes don't ring and aren't played (kept for later)
    holding: np.ndarray  # (U, O, 2) bool: fingers stay down besides the new notes (the hand is at its place)
    press_next: np.ndarray  # (U, O, 2, n) the shape afterwards: fret per string (-1 = none)
    barre_next: np.ndarray  # (U, O, 2) its barre (strings from the highest, 0 = none)


def _hand_shapes(
    press: np.ndarray, ringing: np.ndarray, barre: np.ndarray, position: np.ndarray, opts: _Options
) -> _Shapes:
    """The shape held (U of them): press (U, n) the fret each string is held at (-1 = none), ringing (U, n)
    its note still rings, barre (U,) strings the index finger covers from the highest down (at its fret),
    position (U,) the hand's position.

    Notes that fit the shape (a fret it holds on that string, the barre's fret on a string under it, an open
    string neither held nor under the barre; the hand where it is) keep it. Anything else makes a new shape:
    the new notes + the fingers that stay inside the hand and fit with them (way 0: all of them, if they fit;
    way 1: the ringing ones), the others come up; ringing ones that don't fit are let go (cut). It costs the
    fingers put down; an open string under the old barre lifts it. The search picks the way: fingers kept
    for later cost a little per step (idle), so a shape stays only when its fingers are used again."""
    n = press.shape[1]
    used = opts.used[None, :, :]
    played = np.where(opts.used, opts.fret_on, -1).astype(np.int16)[None, :, :]  # (1, O, n): 0 = open
    new = np.where(played > 0, played, -1).astype(np.int16)
    opens = used & (played == 0)
    pos = opts.position[None, :]
    ring = ringing[:, None, :]
    under = ((np.arange(n)[None, :] >= n - barre[:, None]) & (barre[:, None] > 0))[:, None, :]
    # the barre is part of the shape: every string under it is held at its fret (unless a finger is higher)
    held = np.where(under & (press[:, None, :] <= 0), position[:, None, None], press[:, None, :])  # (U, 1, n)
    same_place = position[:, None] == opts.position[None, :]  # (U, O)

    # the notes fit the shape: it stays (way 1: without the fingers that are neither ringing nor played)
    fit_fret = (played > 0) & (held == played)
    fit_open = (played == 0) & (held <= 0) & ~under
    fits = same_place & ~(used & ~(fit_fret | fit_open)).any(axis=2)
    fit_press = np.where(used & (played > 0), played, held)  # (U, O, n)
    fit_shrunk = np.where(used | ring, fit_press, -1)
    fit_shrunk_barre = _grip(fit_shrunk, opens, pos)[2]

    # else a new shape
    down = (held > 0) & ~used
    inside = down & (held >= opts.position[None, :, None]) & (held <= opts.top[None, :, None])
    ring_in = inside & ring
    cut_move = (down & ~inside & ring).sum(axis=2)

    def grip_with(stay: np.ndarray, carry: np.ndarray | None = None) -> tuple[np.ndarray, ...]:
        """The new notes + these held fingers. carry (U, O): the old barre stays down (one finger, the
        others on top of it), also where its strings are played higher now."""
        frets = np.where(used, new, np.where(stay, held, -1))
        fingers, limit, b = _grip(frets, opens, pos)
        if carry is not None:
            on_barre = under & (frets == position[:, None, None])
            others = _grip(np.where(on_barre, -1, frets), opens, pos)[0] + 1
            fingers = np.where(carry, others, fingers)
            limit = np.where(carry, FINGERS, limit)
            b = np.where(carry, np.maximum(barre[:, None], b), b)
        return frets, fingers, fingers <= limit, b

    carry = same_place & (barre > 0)[:, None] & ~(opens & under).any(axis=2)
    all_frets, all_n, all_ok, all_b = grip_with(inside, carry)
    ring_frets, ring_n, ring_ok, ring_b = grip_with(ring_in)
    new_n, _, new_b = _grip(new, opens, pos)  # (1, O)
    new_frets = np.broadcast_to(new, all_frets.shape)
    release = np.where(ring_ok, 0, ring_in.sum(axis=2))
    ring_way = (
        np.where(ring_ok[..., None], ring_frets, new_frets),
        np.where(ring_ok, ring_n, new_n),
        np.where(ring_ok, ring_b, new_b),
    )
    keep_way = (
        np.where(all_ok[..., None], all_frets, ring_way[0]),
        np.where(all_ok, all_n, ring_way[1]),
        np.where(all_ok, all_b, ring_way[2]),
    )
    again = used & (played > 0) & (held == played)  # the same fret played again: the finger is already there

    def placed_for(frets: np.ndarray, fingers: np.ndarray) -> np.ndarray:
        stay = (frets > 0) & ~used & (held > 0)
        already = np.where(again, played, np.where(stay, held, -1))
        return np.maximum(fingers - _grip(already, opens, pos)[0], 0)

    ways = []
    for way, (frets, fingers, b) in enumerate((keep_way, ring_way)):
        next_press = np.where(fits[..., None], fit_press if way == 0 else fit_shrunk, frets).astype(np.int16)
        next_barre = np.where(fits, barre[:, None] if way == 0 else fit_shrunk_barre, b)
        placed = np.where(fits, 0, placed_for(frets, fingers))
        stays = (next_press > 0) & ~used
        ways.append(
            dict(
                cut_move=np.where(fits, 0, cut_move),
                cut_release=np.where(fits, 0, release),
                placed=placed,
                reused=np.maximum(new_n - placed, 0),
                lift=same_place & (opens & under).any(axis=2) & ~fits,
                idle=_grip(np.where(stays & ~ring, next_press, -1), opens, pos)[0],  # fingers (a barre = 1)
                holding=stays.any(axis=2) | (next_barre > 0),
                press_next=next_press,
                barre_next=next_barre,
            )
        )
    return _Shapes(
        **{
            key: np.stack([ways[0][key], ways[1][key]], axis=2)
            for key in ways[0]
        }
    )


def _shown_shape(press: np.ndarray, barre: int, position: int, n: int, capo: int) -> tuple[list, list, list]:
    """A shape as the fretboard shows it (strings 1 = highest, frets from the capo): (barre [fret, 1, last
    string] or [], partial barres [[fret, from, to], ...] (another finger across adjacent strings), held
    [[string, fret], ...] (every string pressed, the barre's strings too))."""
    frets = [int(f) for f in press]
    for s in range(n - barre, n):  # under the barre and not held higher: at the barre's fret
        if frets[s] <= 0:
            frets[s] = position
    held = [[n - s, frets[s] - capo] for s in range(n) if frets[s] > 0]
    partials: list[list[int]] = []
    s = 0
    while s < n:
        e = s
        while e + 1 < n and frets[e + 1] == frets[s]:
            e += 1
        on_barre = barre and frets[s] == position and s >= n - barre
        if frets[s] > 0 and e > s and not on_barre:
            partials.append([frets[s] - capo, n - e, n - s])
        s = e + 1
    return ([position - capo, 1, barre] if barre else []), partials, held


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
    # the search runs over (option, way) pairs: index = option * 2 + way (see _Shapes)
    kept: list[np.ndarray] = []  # per step: indices of the kept (option, way) pairs
    back: list[np.ndarray] = []  # per step: per kept option, the index (in the step before's kept) it came from
    options: list[_Options] = []
    presses: list[np.ndarray] = []  # per step: per kept option, the shape held after it (K, n)
    barres: list[np.ndarray] = []  # per step: per kept option, that shape's barre (K,)
    total = ring_end = ring_pitch = press = barre = None
    shapes: _Shapes | None = None
    state_of = np.zeros(0, dtype=int)
    prev: _Options | None = None
    prev_time = 0.0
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
        hold = np.repeat(opts.hold, 2)
        if prev is None:
            cost = np.where(np.arange(len(hold)) % 2 == 0, hold, np.inf)  # nothing held yet: one way
            came_from = np.zeros(len(cost), dtype=int)
            state_from = None
        else:
            prev_members = steps[index - 1]
            prev_o = kept[-1] // 2
            pos_a = prev.position[prev_o]
            # moving the hand
            d = np.abs(pos_a[:, None] - opts.position[None, :])
            dt = max(time - prev_time, 0.0)
            move = _multiplier(prefs.avoid_moving) * (
                W_SHIFT * (d > 0) + W_MOVE * d + W_FAST * d / (dt + MOVE_TIME_PAD)
            )
            # cutting notes that still ring with another note on their string
            active = ring_end > time + RING_EPS  # (A, n)
            cut_use = active[:, None, :] & opts.used[None, :, :] & (ring_pitch[:, None, :] != opts.pitch_on[None, :, :])
            let = W_CUT * _multiplier(prefs.let_ring)
            # the shape held (once per distinct one: many kept paths hold the same): kept, or a new one
            # (putting fingers down, letting go of / moving away from ringing ones, lifting the barre)
            ringing = active & (press > 0)
            states, state_of = np.unique(
                np.concatenate(
                    [press, ringing, barre[:, None], pos_a[:, None]], axis=1, dtype=np.int32
                ),
                axis=0,
                return_inverse=True,
            )
            state_of = state_of.reshape(-1)
            shapes = _hand_shapes(
                states[:, :n], states[:, n : 2 * n].astype(bool), states[:, 2 * n], states[:, 2 * n + 1], opts
            )
            per_state = (  # (U, O, 2)
                let * (shapes.cut_move + shapes.cut_release)
                + W_PLACE * shapes.placed
                + W_LIFT * shapes.lift
                + W_IDLE * shapes.idle
                - W_FRETTED * _multiplier(prefs.prefer_low) * shapes.reused  # a finger already down is free
                # only open strings, but fingers still down: the hand is up there all the same
                + W_HEIGHT * _multiplier(prefs.prefer_low) * (opts.position - neck.capo - 1)[None, :, None]
                * (shapes.holding & ~opts.fretted[None, :, None])
            )
            trans = move + let * cut_use.sum(axis=2)
            # a pitch still ringing on another string played again (doubled instead of played on its string)
            for other in range(n):
                ring_on = np.where(active[:, other], ring_pitch[:, other], -2)  # (A,)
                same = opts.used[None, :, :] & (opts.pitch_on[None, :, :] == ring_on[:, None, None])
                same[:, :, other] = False
                trans = trans + W_OTHER_STRING * same.sum(axis=2)
            # the same pitch as the step before on another string
            prev_strings = prev.strings[prev_o]
            for b_j, i in enumerate(members):
                for a_j, i_prev in enumerate(prev_members):
                    if notes[i_prev].pitch == notes[i].pitch:
                        sa, sb = prev_strings[:, a_j], opts.strings[:, b_j]
                        trans = trans + W_OTHER_STRING * (
                            (sa[:, None] != sb[None, :]) & (sa[:, None] >= 0) & (sb[None, :] >= 0)
                        )
            full = (total[:, None] + trans)[:, :, None] + per_state[state_of]  # (A, O, 2)
            full = full.reshape(len(total), -1)
            came_from = np.argmin(full, axis=0)
            cost = full[came_from, np.arange(full.shape[1])] + hold
            state_from = came_from

        keep = np.argsort(cost, kind="stable")[:BEAM]
        kept.append(keep)
        back.append(came_from[keep])
        total = cost[keep]
        keep_o, keep_way = keep // 2, keep % 2
        used = opts.used[keep_o]
        if state_from is None or shapes is None:
            ring_end = np.zeros((len(keep), n))
            ring_pitch = np.full((len(keep), n), -1, dtype=np.int16)
            press = np.where(used & (opts.fret_on[keep_o] > 0), opts.fret_on[keep_o], -1).astype(np.int16)
            barre = _grip(press, used & (opts.fret_on[keep_o] == 0), opts.position[keep_o])[2]
        else:
            src = state_from[keep]
            ring_end, ring_pitch = ring_end[src], ring_pitch[src]
            press = shapes.press_next[state_of[src], keep_o, keep_way]
            barre = shapes.barre_next[state_of[src], keep_o, keep_way]
        ring_end = np.where(used, opts.end_on[keep_o], ring_end)
        ring_pitch = np.where(used, opts.pitch_on[keep_o], ring_pitch)
        presses.append(press)
        barres.append(barre)
        options.append(opts)
        prev = opts
        prev_time = time

    # ----- pass 3: back from the cheapest last option -----
    chosen = [0] * len(steps)
    chosen_k = [0] * len(steps)  # the index among the step's kept options
    k_index = int(np.argmin(total))
    for index in range(len(steps) - 1, -1, -1):
        chosen_k[index] = k_index
        chosen[index] = int(kept[index][k_index]) // 2
        k_index = int(back[index][k_index])

    # the shape of each step for the fretboard: a stretch of steps where the shape only grows (the same place,
    # nothing let go, no string played open in the stretch gets pressed) is one shape, shown whole from its
    # first step (the hand grips it before playing it)
    path = [
        (presses[i][chosen_k[i]], int(barres[i][chosen_k[i]]), int(options[i].position[chosen[i]]))
        for i in range(len(steps))
    ]

    def pressing(press: np.ndarray, barre: int) -> np.ndarray:
        return (press > 0) | (np.arange(n) >= n - barre) & (barre > 0)

    shown = [path[0]] * len(steps)
    first = 0
    opened = options[0].used[chosen[0]] & (options[0].fret_on[chosen[0]] == 0)  # played open in the stretch
    for i in range(1, len(steps) + 1):
        if i < len(steps):
            (a, ba, pa), (b, bb, pb) = path[i - 1], path[i]
            o_i = chosen[i]
            open_now = options[i].used[o_i] & (options[i].fret_on[o_i] == 0)
            grows = pa == pb and bb >= ba and bool(np.all((a <= 0) | (b == a)))
            if grows and not (opened & pressing(b, bb)).any():
                opened = opened | open_now
                continue
            opened = open_now
        for j in range(first, i):
            shown[j] = path[i - 1]
        first = i

    out_notes = [NoteOut(0, -1) for _ in notes]
    out_steps: list[StepOut] = []
    last_position = None
    last_time = 0.0
    for index, members in enumerate(steps):
        opts, o = options[index], chosen[index]
        time = notes[members[0]].start_sec
        barre, partials, held = _shown_shape(*shown[index], n, capo)
        for j, i in enumerate(members):
            s, f, h = int(opts.strings[o, j]), int(opts.frets[o, j]), int(opts.nodes[o, j])
            if s < 0:
                in_range = any(0 <= notes[i].pitch - p <= max_fret - capo for p in open_pitches)
                out_notes[i] = NoteOut(0, -1, LEFT_OUT_FIT if in_range else LEFT_OUT_RANGE)
            elif h > 0:
                out_notes[i] = NoteOut(n - s, h - capo, harmonic=True)
            else:
                out_notes[i] = NoteOut(n - s, 0 if f == 0 else f - capo, artificial=bool(opts.artificial[o, j]))
        position = int(opts.position[o])
        hard = False
        if last_position is not None:
            d = abs(position - last_position)
            hard = d >= HARD_JUMP_FRETS and d / max(time - last_time, 1e-3) > HARD_JUMP_SPEED
        out_steps.append(
            StepOut(
                first_note=members[0],
                position=position - capo,
                reach=int(opts.top[o]) - capo,
                fretted=bool(opts.fretted[o]),
                big_stretch=bool(opts.stretch[o] > BIG_STRETCH),
                hard_jump=hard,
                barre=barre,
                partials=partials,
                held=held,
            )
        )
        last_position, last_time = position, time
    return FretResult(out_notes, out_steps)
