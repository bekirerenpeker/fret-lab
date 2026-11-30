from nicegui import ui


class TabRoll(ui.element, component="tab_roll.js"):
    """A fretboard on top: the hand at the playhead's time (its frets, the pressed frets, barres, the
    sounding strings in color). Below it the fretting over time: one lane per string (highest on top, its tuning on the left), fret numbers at
    the note starts with a faint bar for how long each sounds, the hand position below, left-out notes as
    red marks above. Hover a note for its pitch, string, fret and voice.

    Put it inside an AudioView: it follows its time and zoom, lines up with the waveforms below it and shows
    the same region colors.
    """

    def __init__(self, duration_sec: float) -> None:
        super().__init__()
        self._props["duration"] = duration_sec
        self._props["strings"] = []
        self._props["capo"] = 0
        self._props["notes"] = []
        self._props["left_out"] = []
        self._props["hand"] = []
        self._props["shapes"] = []
        self._props["strokes"] = []
        self._props["max_fret"] = 19

    def set_fretting(self, tuning: list[str], capo: int, max_fret: int, view: dict[str, list]) -> None:
        """tuning: open strings, low -> high; max_fret: on the neck; view: fretting_view(...)."""
        self._props["strings"] = tuning
        self._props["capo"] = capo
        self._props["max_fret"] = max_fret
        self._props["shapes"] = view["shapes"]
        self._props["notes"] = view["notes"]
        self._props["left_out"] = view["left_out"]
        self._props["hand"] = view["hand"]
        self._props["strokes"] = view["strokes"]
