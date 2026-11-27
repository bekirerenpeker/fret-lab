from nicegui import ui

from core.models.rhythm import Rhythm


class BeatLines(ui.element, component="beat_lines.js"):
    """Beat lines (thin) and bar lines (strong, bar number on top) over the lanes put inside it, with an
    info line below (beats per bar, tempo around the playhead).

    Put it inside an AudioView and the lanes inside it: it follows the view's time and zoom like the
    waveforms do, and draws only over their time area.
    """

    def __init__(self, duration_sec: float) -> None:
        super().__init__()
        self._props["duration"] = duration_sec
        self._props["beats"] = []
        self._props["downbeats"] = []
        self._props["beats_per_bar"] = None
        self._props["bar_fit"] = []
        self._props["problems"] = []

    def set_rhythm(self, rhythm: Rhythm) -> None:
        self._props["beats"] = rhythm.beats
        self._props["downbeats"] = rhythm.downbeats
        self._props["beats_per_bar"] = rhythm.beats_per_bar()

    def set_bar_fit(self, flat: list[float]) -> None:
        """Optional: how well each bar fits the grid, flat [start_sec, end_sec, error_beats, merged, free, ...].
        Bars that fit badly get a warm tint, and the info line tells the bar at the playhead."""
        self._props["bar_fit"] = flat

    def set_problems(self, flat: list[float]) -> None:
        """Optional (fretting tab): bars that are hard to play, flat [start_sec, end_sec, left_out, stretches,
        jumps, ...]. They get a red tint, and the info line says what is hard in the bar at the playhead."""
        self._props["problems"] = flat
