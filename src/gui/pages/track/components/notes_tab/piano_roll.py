from nicegui import ui

from core.models.note import Instrument, Note
from gui import settings


def flat_notes(notes: list[Note]) -> list[float]:
    """[start, end, pitch, velocity, start, ...]: compact to send to the browser."""
    return [v for n in notes for v in (round(n.start_sec, 4), round(n.end_sec, 4), n.pitch, n.velocity)]


class PianoRoll(ui.element, component="piano_roll.js"):
    """The notes as bars over time, keys on the left. Put it inside an AudioView: it follows its
    time and zoom, lines up with the waveforms below it and shows the same region colors.
    The pitch range fits the notes found.
    """

    def __init__(self, duration_sec: float, height: int = 420) -> None:
        super().__init__()
        self._props["duration"] = duration_sec
        self._props["height"] = height
        self._props["notes"] = []
        self._props["instruments"] = []
        self._props["noteInstruments"] = []
        self._props["strokes"] = []
        self._props["harmonics"] = []
        self._props["hidden"] = []
        self._props["editMarks"] = False

    def set_notes(self, flat: list[float]) -> None:
        """flat: flat_notes(notes), shared with the synth."""
        self._props["notes"] = flat

    def set_instruments(self, notes: list[Note], instruments: list[Instrument]) -> None:
        """Colour each note by its instrument (when there are several) and show it on hover.
        notes: the same notes (same order) as given to set_notes."""
        index = {i.name: k for k, i in enumerate(instruments)}
        self.set_groups([{"name": i.name, "color": i.color} for i in instruments], [index.get(n.instrument, 0) for n in notes])

    def set_strokes(self, flat: list[float]) -> None:
        """Stroke direction arrows at the top: [start_sec, 1 down / -1 up, from the audio (0/1), ...]."""
        self._props["strokes"] = flat

    def set_harmonics(self, flags: list[int]) -> None:
        """Per note (set_notes order) 0/1: marked as a harmonic (drawn with a bright frame)."""
        self._props["harmonics"] = flags

    def set_hidden(self, flags: list[int]) -> None:
        """Per note (set_notes order) 0/1: hidden (drawn see-through)."""
        self._props["hidden"] = flags

    def edit_marks(self, on_paint) -> None:
        """Let holding the harmonic / hide key (Settings; H / X by default) over notes mark them as harmonics /
        hidden (with Shift: unmark). Shown at once; when the key is let go on_paint(kind, on, [(start_sec, pitch),
        ...]) is called with kind "harmonics" / "hidden" and the notes changed."""
        self._props["editMarks"] = True
        self._props["markKeys"] = {"harmonics": settings.harmonic_shortcut(), "hidden": settings.hide_shortcut()}
        self.on(
            "paint_marks",
            lambda e: on_paint(e.args["kind"], e.args["on"], [(n[0], n[1]) for n in e.args["notes"]]),
        )

    def set_groups(self, groups: list[dict], note_groups: list[int]) -> None:
        """Colour each note by its group (instrument, part, ...; when there are several) and show the group's
        name on hover. groups: [{name, color}]; note_groups: each note's index in groups, in set_notes order."""
        self._props["instruments"] = groups
        self._props["noteInstruments"] = note_groups
