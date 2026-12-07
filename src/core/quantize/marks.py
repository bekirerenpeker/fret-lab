"""Notes marked by hand in the Quantized tab (hover notes, hold a key): as played as natural harmonics (H) or as
hidden (X: left out of the sheet music, fretting and tab). Shift + the key takes the mark off.

A mark is kept by the found note (notes.json) it belongs to: its time (ms) and pitch, so it stays put when
the notes are quantized again (other settings, another rhythm). When the notes are found again (other notes
settings), a mark moves to the found note of its pitch nearest it (within MATCH_SEC). A quantized note is
marked when the found note nearest it (same pitch, within MATCH_SEC) is. How a harmonic is played (string,
node) is the fretting's choice.
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field

from core.models.note import Note

MATCH_SEC = 0.15  # a quantized note / a mark belongs to the found note of its pitch nearest it within this

HARMONICS = "harmonics"
HIDDEN = "hidden"


@dataclass
class NoteMarks:
    """quantize_harmonics.json / quantize_hidden.json."""

    enabled: bool = True  # off: the marks are kept (and shown), but every note is used as a normal note
    notes: list[str] = field(default_factory=list)  # note_key of every marked found note


def note_key(seconds: float, pitch: int) -> str:
    return f"{round(seconds * 1000)}|{pitch}"


class FoundNotes:
    """The found notes, for finding the one a quantized note (or a time + pitch) belongs to."""

    def __init__(self, notes: list[Note]) -> None:
        self.notes = sorted(notes, key=lambda n: n.start_sec)
        self.starts = [n.start_sec for n in self.notes]

    def key(self, seconds: float, pitch: int) -> str:
        """The key of the found note of this pitch nearest seconds (within MATCH_SEC); without one, of the time
        and pitch given."""
        a, b = bisect_left(self.starts, seconds - MATCH_SEC), bisect_right(self.starts, seconds + MATCH_SEC)
        same = [n for n in self.notes[a:b] if n.pitch == pitch]
        if not same:
            return note_key(seconds, pitch)
        nearest = min(same, key=lambda n: abs(n.start_sec - seconds))
        return note_key(nearest.start_sec, pitch)

    def claim(self, mark: str) -> str:
        """The key of the found note a stored mark belongs to now (the notes may have been found again)."""
        ms, pitch = mark.split("|")
        return self.key(int(ms) / 1000, int(pitch))

    def claimed(self, marks: list[str]) -> set[str]:
        return {self.claim(m) for m in marks}
