from collections import Counter
from dataclasses import dataclass, field

import numpy as np

TEMPO_WINDOW_BEATS = 8  # tempo_at: beat intervals looked at around the time


@dataclass
class Rhythm:
    beats: list[float]  # seconds, every beat
    downbeats: list[float]  # seconds, the beats that start a bar (bar 1, 2, 3, ...)
    settings: dict = field(default_factory=dict)  # the RhythmSettings it was calculated with
    calculated_on: str = ""  # guid of the track it was calculated on (this one, or the one it was copied from)

    def beats_per_bar(self) -> int | None:
        """The most common number of beats between two downbeats, or None if there are under 2 bars."""
        beats = np.asarray(self.beats)
        counts = Counter(
            int(np.count_nonzero((beats >= a) & (beats < b))) for a, b in zip(self.downbeats, self.downbeats[1:])
        )
        return counts.most_common(1)[0][0] if counts else None

    def tempo_at(self, time_sec: float) -> float | None:
        """Tempo (BPM) around a time: from the median spacing of the beats near it. None under 2 beats."""
        if len(self.beats) < 2:
            return None
        beats = np.asarray(self.beats)
        intervals = np.diff(beats)
        nearest = int(np.clip(np.searchsorted(beats, time_sec), 0, len(intervals) - 1))
        first = max(0, nearest - TEMPO_WINDOW_BEATS // 2)
        window = intervals[first : first + TEMPO_WINDOW_BEATS]
        return float(60 / np.median(window))
