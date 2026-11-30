import dataclasses

from core.actions.region import flatten_regions
from core.models.note import Note
from core.models.region import Region

DUPLICATE_SEC = 0.03  # same pitch, onsets closer than this = the same note found by two regions


def merge_notes(region_notes: dict[str, list[Note]], regions: list[Region]) -> list[Note]:
    """One list of notes from every region's own notes (region guid -> notes).

    regions: topmost first. A note is kept if its region is the one that wins at the note's start
    (it keeps its full length, even past the region's end). Then, per instrument and pitch: near-duplicates at
    region borders become one note, and a note that runs into the next one is cut where it starts.
    """
    kept: list[Note] = []
    for start, end, region in flatten_regions(regions):
        for note in region_notes.get(region.guid, []):
            if start <= note.start_sec < end:
                kept.append(dataclasses.replace(note, region=region.guid))

    kept.sort(key=lambda n: (n.instrument, n.pitch, n.start_sec))
    merged: list[Note] = []
    for note in kept:
        same = merged and merged[-1].pitch == note.pitch and merged[-1].instrument == note.instrument
        prev = merged[-1] if same else None
        if prev and note.start_sec - prev.start_sec < DUPLICATE_SEC:
            prev.end_sec = max(prev.end_sec, note.end_sec)  # same note twice: keep the first, longest end
            continue
        if prev and prev.end_sec > note.start_sec:
            prev.end_sec = note.start_sec
        merged.append(note)

    merged.sort(key=lambda n: (n.start_sec, n.pitch))
    return merged
