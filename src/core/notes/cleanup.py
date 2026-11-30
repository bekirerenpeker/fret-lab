"""Cleanup of the merged notes (whole track, after the regions are merged).

Each filter = a settings dataclass (the defaults; `enabled` switches it on) + a function
notes -> notes that never changes its input. FILTERS lists them in the order they run.
Adding a filter = its settings + function + one CleanupFilter in FILTERS.
"""

import dataclasses
import statistics
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from core.models.note import Note
from core.processing.models import ui
from core.serialize import class_from_dict

CleanupConfig = dict[str, dict]  # filter id -> its saved settings (missing = defaults)


def _enabled_field(help: str) -> Any:
    return field(default=False, metadata=ui("On", help=help))


def _by_start(notes: list[Note]) -> list[Note]:
    return sorted(notes, key=lambda n: (n.start_sec, n.pitch))


# ---------- merge fragments ----------


@dataclass
class MergeFragmentsSettings:
    enabled: bool = _enabled_field("Turn on when long notes show up chopped into several short pieces.")
    max_gap_ms: int = field(
        default=30,
        metadata=ui(
            "Max gap (ms)",
            min=5,
            max=150,
            step=5,
            help=(
                "Same-pitch notes closer than this become one note. Higher joins more, but can also "
                "join a note that is really played twice quickly (repeated notes, tremolo)."
            ),
        ),
    )


def merge_fragments(notes: list[Note], settings: MergeFragmentsSettings) -> list[Note]:
    """Same pitch and instrument, gap below max_gap_ms: one note (its strength = length-weighted average)."""
    gap = settings.max_gap_ms / 1000
    result: list[Note] = []
    by_pitch: dict[tuple[str, int], list[Note]] = defaultdict(list)
    for note in notes:
        by_pitch[(note.instrument, note.pitch)].append(note)
    for same_pitch in by_pitch.values():
        same_pitch.sort(key=lambda n: n.start_sec)
        current = dataclasses.replace(same_pitch[0])
        for note in same_pitch[1:]:
            if note.start_sec - current.end_sec <= gap:
                a = current.end_sec - current.start_sec
                b = note.end_sec - note.start_sec
                current.velocity = round((current.velocity * a + note.velocity * b) / max(a + b, 1e-9), 3)
                current.end_sec = max(current.end_sec, note.end_sec)
            else:
                result.append(current)
                current = dataclasses.replace(note)
        result.append(current)
    return _by_start(result)


# ---------- overtone filter ----------

OVERTONE_INTERVALS = (12, 19, 24)  # 2nd, 3rd, 4th harmonic: an octave, an octave + fifth, two octaves


@dataclass
class OvertoneFilterSettings:
    enabled: bool = _enabled_field(
        "Turn on when you see high notes that aren't played: the overtones of a plucked string "
        "(an octave, an octave + fifth, two octaves above it) are often picked up as notes."
    )
    strength_ratio: float = field(
        default=0.7,
        metadata=ui(
            "Strength ratio",
            min=0.1,
            max=1.0,
            step=0.05,
            help=(
                "A note is dropped when it is weaker than this times the lower note it could be an "
                "overtone of. Higher: removes more (also some real notes played together with their "
                "octave). Lower: only removes clearly weak overtones."
            ),
        ),
    )
    window_ms: int = field(
        default=50,
        metadata=ui(
            "Start window (ms)",
            min=10,
            max=200,
            step=10,
            help=(
                "How close the two starts must be. The overtone sounds together with its note, so their "
                "starts are close. Higher catches more, but also notes really played right after."
            ),
        ),
    )


def overtone_filter(notes: list[Note], settings: OvertoneFilterSettings) -> list[Note]:
    """Drop notes that start with a clearly stronger note 12 / 19 / 24 semitones below them."""
    window = settings.window_ms / 1000
    by_pitch: dict[int, list[Note]] = defaultdict(list)
    for note in _by_start(notes):
        by_pitch[note.pitch].append(note)
    starts = {pitch: [n.start_sec for n in group] for pitch, group in by_pitch.items()}

    def is_overtone(note: Note) -> bool:
        for interval in OVERTONE_INTERVALS:
            lower = by_pitch.get(note.pitch - interval)
            if not lower:
                continue
            first = bisect_left(starts[note.pitch - interval], note.start_sec - window)
            last = bisect_right(starts[note.pitch - interval], note.start_sec + window)
            if any(note.velocity < settings.strength_ratio * other.velocity for other in lower[first:last]):
                return True
        return False

    return [n for n in _by_start(notes) if not is_overtone(n)]


# ---------- loudness floor ----------


@dataclass
class LoudnessFloorSettings:
    enabled: bool = _enabled_field(
        "Turn on to drop faint ghost notes: notes much weaker than the ones played around them."
    )
    ratio: float = field(
        default=0.4,
        metadata=ui(
            "Ratio",
            min=0.05,
            max=1.0,
            step=0.05,
            help=(
                "A note is dropped when it is weaker than this times the typical (median) strength of "
                "the notes around it. Higher removes more; too high also removes soft notes that are "
                "really played (grace notes, quiet inner voices)."
            ),
        ),
    )
    window_sec: float = field(
        default=1.0,
        metadata=ui(
            "Window (s)",
            min=0.25,
            max=5.0,
            step=0.25,
            help=(
                "How far around a note to look for the typical strength. Shorter follows quick changes "
                "in loudness (soft and loud parts close together); longer is steadier."
            ),
        ),
    )


def loudness_floor(notes: list[Note], settings: LoudnessFloorSettings) -> list[Note]:
    """Drop notes weaker than ratio x the median strength of the notes starting within ±window."""
    ordered = _by_start(notes)
    starts = [n.start_sec for n in ordered]
    kept = []
    for note in ordered:
        first = bisect_left(starts, note.start_sec - settings.window_sec)
        last = bisect_right(starts, note.start_sec + settings.window_sec)
        typical = statistics.median(n.velocity for n in ordered[first:last])
        if note.velocity >= settings.ratio * typical:
            kept.append(note)
    return kept


# ---------- note cap ----------


@dataclass
class NoteCapSettings:
    enabled: bool = _enabled_field(
        "Turn on to never have more notes at once than the guitar has strings: where too many overlap, "
        "the weakest go."
    )
    max_notes: int = field(
        default=6,
        metadata=ui(
            "Max notes at once",
            min=1,
            max=12,
            step=1,
            help=(
                "6 for a standard guitar (7 for a 7-string). Lower it for parts you know are thinner, "
                "e.g. 1-2 for a single-line melody."
            ),
        ),
    )


def note_cap(notes: list[Note], settings: NoteCapSettings) -> list[Note]:
    """Never more than max_notes sounding at once.

    When a new note makes too many, the weakest sounding one goes: if that's the new note it is
    dropped; if it's an older one, it is ended there (its string is needed for the new note).
    """
    result: list[Note] = []
    dropped: set[int] = set()  # id() of dropped notes (copies, so ids are unique)
    sounding: list[Note] = []
    for note in _by_start(notes):
        note = dataclasses.replace(note)
        sounding = [n for n in sounding if n.end_sec > note.start_sec]
        sounding.append(note)
        result.append(note)
        while len(sounding) > settings.max_notes:
            weakest = min(sounding, key=lambda n: n.velocity)
            sounding = [n for n in sounding if n is not weakest]
            if weakest.start_sec < note.start_sec:
                weakest.end_sec = note.start_sec
            else:
                dropped.add(id(weakest))  # started together with (or is) the new note: drop it
    return [n for n in result if id(n) not in dropped]


# ---------- registry ----------


@dataclass(frozen=True)
class CleanupFilter:
    id: str
    name: str
    description: str
    settings: type
    run: Callable[[list[Note], Any], list[Note]]


FILTERS: list[CleanupFilter] = [
    CleanupFilter(
        "merge_fragments",
        "Merge fragments",
        "Joins pieces of the same note that were cut apart by tiny gaps.",
        MergeFragmentsSettings,
        merge_fragments,
    ),
    CleanupFilter(
        "overtone_filter",
        "Overtone filter",
        "Removes high notes that are just the overtones of a stronger lower note.",
        OvertoneFilterSettings,
        overtone_filter,
    ),
    CleanupFilter(
        "loudness_floor",
        "Loudness floor",
        "Removes faint ghost notes, compared to the notes around them.",
        LoudnessFloorSettings,
        loudness_floor,
    ),
    CleanupFilter(
        "note_cap",
        "Six-note cap",
        "No more notes at once than the guitar has strings; the weakest go first.",
        NoteCapSettings,
        note_cap,
    ),
]


def apply_cleanup(notes: list[Note], config: CleanupConfig) -> list[Note]:
    """Run the enabled filters, in FILTERS order."""
    for cleanup_filter in FILTERS:
        settings = class_from_dict(cleanup_filter.settings, config.get(cleanup_filter.id, {}))
        if settings.enabled:
            notes = cleanup_filter.run(notes, settings)
    return notes
