from nicegui import ui

from core.models.note import Note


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

    def set_notes(self, flat: list[float]) -> None:
        """flat: flat_notes(notes), shared with the synth."""
        self._props["notes"] = flat
