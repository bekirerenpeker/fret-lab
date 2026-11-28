"""Giving every note a string and a fret: one search over the whole piece (see FRETTING_PLAN.md, section 5).

Pass 1, per step (a spot where notes start): every way to put its notes on different strings, combined with
every hand position that reaches them, each with what it costs to hold (stretch, fretted notes, height,
bass on high strings, ...). Pass 2, forward: for each option, the cheapest total from any option of the step
before (moving the hand, cutting notes that still ring, ...) and where it came from; only the best BEAM
options of each step are kept. Pass 3: from the cheapest last option back -> every step's choice.

Internally strings count from the lowest (0) and frets are on the neck (not from the capo; 0 = open).
"""

from collections.abc import Hashable
from dataclasses import dataclass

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
W_FRETTED = 0.4  # per fretted note (x prefer_low): open strings are easier
W_HEIGHT = 0.12  # per fret the hand is above the first one (x prefer_low)
W_BASS_HIGH = 1.0  # per string a bass note is above the lower half of the strings (guitars only)
W_CROSSED = 1.5  # per pair of notes on strings in the other order than their pitches

# ----- moving costs (between steps) -----
W_SHIFT = 1.0  # any move of the hand (x avoid_moving)
W_MOVE = 0.3  # per fret moved (x avoid_moving)
W_FAST = 0.12  # per fret moved / second there is for it (x avoid_moving)
MOVE_TIME_PAD = 0.05  # seconds added to the time there is (no dividing by ~0)
W_CUT = 2.5  # per note that should still ring and is cut (x let_ring)
W_OTHER_STRING = 0.8  # the same pitch as the step before, on another string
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


@dataclass
class NoteOut:
    string: int  # 1 = highest (as in tab); 0 = left out
    fret: int  # from the capo; -1 = left out
    reason: str = ""  # why it was left out


@dataclass
class StepOut:
    first_note: int  # index of the step's first note (in the order the notes were given)
    position: int  # index finger's fret, from the capo
    reach: int  # highest fret covered, from the capo
    fretted: bool
    big_stretch: bool
    hard_jump: bool  # the move here from the step before
    # the shape the hand holds (the notes played + held; strings 1 = highest, frets from the capo), for the
    # fretboard:
    barre: list[int]  # [fret, from string, to string]: the index finger across them; [] = none
    partials: list[list[int]]  # [[fret, from string, to string], ...]: another finger across adjacent strings
    held: list[list[int]]  # [[string, fret], ...]: fretted notes from before still held down (still ringing)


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
    frets: np.ndarray  # (O, k) fret on the neck, 0 = open, -1 = left out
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
    neck: _Neck,
    prefs: FrettingPreferences,
) -> _Options:
    n = len(neck.open)
    k = len(pitches)
    usable = neck.max_fret - neck.capo
    candidates: list[list[tuple[int, int]]] = []
    for pitch in pitches:
        c = []
        for s, open_pitch in enumerate(neck.open):
            rel = pitch - open_pitch
            if 0 <= rel <= usable:
                c.append((s, 0 if rel == 0 else neck.capo + rel))
        candidates.append(c)
    out_of_range = sum(1 for c in candidates if not c)
    in_range = k - out_of_range

    tops = neck.tops(prefs.max_stretch)
    max_span = int(max(tops[p] - p for p in neck.positions)) if len(neck.positions) else 0
    order = sorted(range(k), key=lambda j: len(candidates[j]))  # fewest choices first: prunes early

    def search(max_leave: int) -> list[tuple[list[int], list[int]]]:
        found: list[tuple[list[int], list[int]]] = []
        strings = [-1] * k
        frets = [-1] * k

        def go(i: int, used: int, low: int, high: int, left: int) -> None:
            if i == k:
                found.append((strings.copy(), frets.copy()))
                return
            j = order[i]
            for s, f in candidates[j]:
                if used >> s & 1:
                    continue
                lo, hi = (min(low, f), max(high, f)) if f > 0 else (low, high)
                if f > 0 and hi - lo > max_span:
                    continue
                strings[j], frets[j] = s, f
                go(i + 1, used | 1 << s, lo, hi, left)
            if left < max_leave:
                strings[j], frets[j] = -1, -1
                go(i + 1, used, low, high, left + 1)
            strings[j], frets[j] = -1, -1

        go(0, 0, 10**6, -1, 0)
        return found

    max_leave = out_of_range + max(0, in_range - n) + (1 if in_range >= 3 else 0)
    assignments = search(max_leave)
    while not any(_fits(s, f, tops, neck) for s, f in assignments):
        max_leave += 1  # nothing fits the hand: more notes may be left out
        assignments = search(max_leave)

    low_w = _multiplier(prefs.prefer_low)
    rows = []  # (strings, frets, position, top, hold, stretch, fretted)
    half = n // 2 - 1
    voices_matter = n not in BASS_STRING_COUNTS  # on a bass guitar everything is bass
    for strings, frets in assignments:
        fretted = [f for f in frets if f > 0]
        left = sum(1 for s in strings if s < 0)
        base = W_LEAVE_OUT * left
        for j in range(k):
            s = strings[j]
            if voices_matter and s >= 0 and voices[j] == VOICE_BASS:
                base += W_BASS_HIGH * max(0, s - half)
        for a in range(k):  # pitches go up; strings should too
            for b in range(a + 1, k):
                if strings[a] >= 0 and strings[b] >= 0 and strings[a] > strings[b]:
                    base += W_CROSSED
        if not fretted:
            for p in neck.positions:
                rows.append((strings, frets, int(p), int(tops[p]), base, 0.0, False))
            continue
        lo, hi = min(fretted), max(fretted)
        at_low = sum(1 for f in fretted if f == lo)
        barre = _fingers(strings, frets, index_on_lowest=True)  # hand at the lowest fret
        lower = _fingers(strings, frets, index_on_lowest=False)  # hand lower: index finger idle
        if barre[0] > FINGERS and lower[0] > FINGERS - 1:
            continue
        base += W_FRETTED * low_w * len(fretted)
        for p in range(max(neck.capo + 1, hi - max_span), lo + 1):
            if tops[p] < hi:
                continue
            if p == lo:
                if barre[0] > FINGERS:
                    continue
                extra = (W_BARRE if at_low >= 2 else 0.0) + W_PARTIAL_BARRE * barre[1]
            else:
                if lower[0] > FINGERS - 1:
                    continue
                extra = W_PARTIAL_BARRE * lower[1]
            stretch = max(0.0, float(_Neck.span(p, hi) - _Neck.span(p, p + COMFORT_FRETS)))
            hold = base + extra + W_STRETCH * stretch + W_HEIGHT * low_w * (p - neck.capo - 1)
            rows.append((strings, frets, p, int(tops[p]), hold, stretch, True))

    if len(rows) > MAX_OPTIONS:
        rows.sort(key=lambda r: r[4])
        rows = rows[:MAX_OPTIONS]
    count = len(rows)
    strings = np.array([r[0] for r in rows], dtype=np.int16).reshape(count, k)
    frets = np.array([r[1] for r in rows], dtype=np.int16).reshape(count, k)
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
        position=np.array([r[2] for r in rows]),
        top=np.array([r[3] for r in rows]),
        hold=np.array([r[4] for r in rows]),
        stretch=np.array([r[5] for r in rows]),
        fretted=np.array([r[6] for r in rows], dtype=bool),
        used=used,
        pitch_on=pitch_on,
        fret_on=fret_on,
        end_on=end_on,
    )


def _fingers(strings: list[int], frets: list[int], index_on_lowest: bool) -> tuple[int, int]:
    """(fingers needed for the fretted notes, fingers lying across adjacent strings).

    Notes on adjacent strings on the same fret can share one finger (a partial barre, as in the A shape).
    index_on_lowest: the hand is at the lowest fret, so the index finger takes every note there (a barre,
    adjacent or not). Otherwise the index finger is idle (the hand is lower) and only the others play.
    """
    by_fret: dict[int, list[int]] = {}
    for s, f in zip(strings, frets):
        if f > 0:
            by_fret.setdefault(f, []).append(s)
    if not by_fret:
        return 0, 0
    lo = min(by_fret)
    fingers = partial = 0
    for f, on in by_fret.items():
        if index_on_lowest and f == lo:
            fingers += 1
            continue
        on.sort()
        fingers += 1 + sum(1 for a, b in zip(on, on[1:]) if b != a + 1)
        partial += any(b == a + 1 for a, b in zip(on, on[1:]))
    return fingers, partial


def _shape(
    strings: list[int], frets: list[int], position: int, n: int, capo: int
) -> tuple[list[int], list[list[int]]]:
    """The barre and partial barres of a chosen option, as _fingers counts them (strings 1 = highest, frets
    from the capo): the hand at the lowest fret with 2+ notes there = the index finger across them (adjacent
    or not); runs of adjacent strings on one of the other frets (all frets with the hand lower) = one finger
    across them."""
    by_fret: dict[int, list[int]] = {}
    for s, f in zip(strings, frets):
        if s >= 0 and f > 0:
            by_fret.setdefault(f, []).append(s)
    if not by_fret:
        return [], []
    lo = min(by_fret)
    barre: list[int] = []
    partials: list[list[int]] = []
    for f, on in sorted(by_fret.items()):
        on.sort()
        if position == lo and f == lo:
            if len(on) >= 2:
                barre = [f - capo, n - on[-1], n - on[0]]
            continue
        run = [on[0]]
        for s in [*on[1:], None]:
            if s is not None and s == run[-1] + 1:
                run.append(s)
                continue
            if len(run) >= 2:
                partials.append([f - capo, n - run[-1], n - run[0]])
            if s is not None:
                run = [s]
    return barre, partials


def _fits(strings: list[int], frets: list[int], tops: np.ndarray, neck: _Neck) -> bool:
    """Some hand position reaches all fretted notes with the fingers there are."""
    fretted = [f for f in frets if f > 0]
    if not fretted:
        return True
    lo, hi = min(fretted), max(fretted)
    if tops[lo] >= hi and _fingers(strings, frets, index_on_lowest=True)[0] <= FINGERS:
        return True
    if _fingers(strings, frets, index_on_lowest=False)[0] > FINGERS - 1:
        return False
    return any(tops[p] >= hi for p in range(neck.capo + 1, lo))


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
    kept: list[np.ndarray] = []  # per step: indices of the kept options
    back: list[np.ndarray] = []  # per step: per kept option, the index (in the step before's kept) it came from
    options: list[_Options] = []
    total = ring_end = ring_pitch = ring_fret = None
    prev: _Options | None = None
    prev_time = 0.0
    for index, members in enumerate(steps):
        prefs = preferences.get(notes[members[0]].region) or default
        time = notes[members[0]].start_sec
        opts = _step_options(
            [notes[i].pitch for i in members],
            [notes[i].voice for i in members],
            [notes[i].end_sec for i in members],
            neck,
            prefs,
        )
        if prev is None:
            cost = opts.hold
            came_from = np.zeros(len(cost), dtype=int)
            state_from = None
        else:
            prev_members = steps[index - 1]
            pos_a = prev.position[kept[-1]]
            # moving the hand
            d = np.abs(pos_a[:, None] - opts.position[None, :])
            dt = max(time - prev_time, 0.0)
            move = _multiplier(prefs.avoid_moving) * (
                W_SHIFT * (d > 0) + W_MOVE * d + W_FAST * d / (dt + MOVE_TIME_PAD)
            )
            # cutting notes that still ring: another note on their string, or the hand leaving a fretted one
            active = ring_end > time + RING_EPS  # (A, n)
            cut_use = active[:, None, :] & opts.used[None, :, :] & (ring_pitch[:, None, :] != opts.pitch_on[None, :, :])
            held = active & (ring_fret > 0)
            off_hand = (ring_fret[:, None, :] < opts.position[None, :, None]) | (
                ring_fret[:, None, :] > opts.top[None, :, None]
            )
            cut_move = held[:, None, :] & off_hand & ~opts.used[None, :, :]
            cuts = (cut_use | cut_move).sum(axis=2)
            trans = move + W_CUT * _multiplier(prefs.let_ring) * cuts
            # the same pitch as the step before on another string
            prev_strings = prev.strings[kept[-1]]
            for b_j, i in enumerate(members):
                for a_j, i_prev in enumerate(prev_members):
                    if notes[i_prev].pitch == notes[i].pitch:
                        sa, sb = prev_strings[:, a_j], opts.strings[:, b_j]
                        trans = trans + W_OTHER_STRING * (
                            (sa[:, None] != sb[None, :]) & (sa[:, None] >= 0) & (sb[None, :] >= 0)
                        )
            full = total[:, None] + trans
            came_from = np.argmin(full, axis=0)
            cost = full[came_from, np.arange(full.shape[1])] + opts.hold
            state_from = came_from

        keep = np.argsort(cost, kind="stable")[:BEAM]
        kept.append(keep)
        back.append(came_from[keep])
        total = cost[keep]
        if state_from is None:
            ring_end = np.zeros((len(keep), n))
            ring_pitch = np.full((len(keep), n), -1, dtype=np.int16)
            ring_fret = np.full((len(keep), n), -1, dtype=np.int16)
        else:
            src = state_from[keep]
            ring_end, ring_pitch, ring_fret = ring_end[src], ring_pitch[src], ring_fret[src]
        used = opts.used[keep]
        ring_end = np.where(used, opts.end_on[keep], ring_end)
        ring_pitch = np.where(used, opts.pitch_on[keep], ring_pitch)
        ring_fret = np.where(used, opts.fret_on[keep], ring_fret)
        options.append(opts)
        prev = opts
        prev_time = time

    # ----- pass 3: back from the cheapest last option -----
    chosen = [0] * len(steps)
    k_index = int(np.argmin(total))
    for index in range(len(steps) - 1, -1, -1):
        chosen[index] = int(kept[index][k_index])
        k_index = int(back[index][k_index])

    out_notes = [NoteOut(0, -1) for _ in notes]
    out_steps: list[StepOut] = []
    last_position = None
    last_time = 0.0
    path_end = np.zeros(n)  # per string: when its note stops ringing (along the chosen path)
    path_fret = np.full(n, -1)  # per string: the fret of that note (on the neck)
    for index, members in enumerate(steps):
        opts, o = options[index], chosen[index]
        time = notes[members[0]].start_sec
        # what is still held down from before (as the search counts it): ringing, fretted, string not played
        # again and inside the hand; a fretted note the hand moved away from is cut
        held: list[list[int]] = []
        held_strings: list[int] = []
        for s_ in range(n):
            if opts.used[o, s_] or path_fret[s_] <= 0 or path_end[s_] <= time + RING_EPS:
                continue
            if opts.position[o] <= path_fret[s_] <= opts.top[o]:
                held.append([n - s_, int(path_fret[s_]) - capo])
                held_strings.append(s_)
            else:
                path_end[s_] = time
        # the shape: the notes played here + the ones still held down
        barre, partials = _shape(
            [int(x) for x in opts.strings[o]] + held_strings,
            [int(x) for x in opts.frets[o]] + [int(path_fret[s_]) for s_ in held_strings],
            int(opts.position[o]),
            n,
            capo,
        )
        used_now = opts.used[o]
        path_end = np.where(used_now, opts.end_on[o], path_end)
        path_fret = np.where(used_now, opts.fret_on[o], path_fret)
        for j, i in enumerate(members):
            s, f = int(opts.strings[o, j]), int(opts.frets[o, j])
            if s < 0:
                in_range = any(0 <= notes[i].pitch - p <= max_fret - capo for p in open_pitches)
                out_notes[i] = NoteOut(0, -1, LEFT_OUT_FIT if in_range else LEFT_OUT_RANGE)
            else:
                out_notes[i] = NoteOut(n - s, 0 if f == 0 else f - capo)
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
