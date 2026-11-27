from bisect import bisect_right
from collections import Counter
from fractions import Fraction
from math import floor

import numpy as np

from core.models.rhythm import Rhythm

DEFAULT_BEATS_PER_BAR = 4  # when the rhythm has under 2 bars to tell


class BeatGrid:
    """The rhythm's beats and bars as a musical-time ruler.

    A beat position counts beats from bar 1's first beat (0 = the rhythm's first downbeat, 1.5 = halfway
    through the beat after it, -1 = the beat before it). Between two beats the time is interpolated, so
    tempo changes and rubato are followed. Before the first / after the last beat the grid goes on with
    the nearest beat spacing, and the bars go on in bars of the most common beats per bar.
    """

    def __init__(self, rhythm: Rhythm) -> None:
        beats = np.asarray(rhythm.beats, dtype=float)
        if len(beats) < 2:
            raise ValueError("The rhythm needs at least 2 beats")
        # the beat each downbeat falls on (they are among the beats; nearest one to be safe)
        down_index = sorted({int(np.argmin(np.abs(beats - d))) for d in rhythm.downbeats})
        if not down_index:
            down_index = [0]  # no bars found: the first beat starts bar 1
        first = down_index[0]
        self._times = beats
        self._index = np.arange(len(beats), dtype=float) - first  # beat position of each rhythm beat
        self.bar_starts = [i - first for i in down_index]  # beat position of bar 1, 2, ... (integers)
        counts = Counter(b - a for a, b in zip(self.bar_starts, self.bar_starts[1:]))
        self.beats_per_bar = counts.most_common(1)[0][0] if counts else DEFAULT_BEATS_PER_BAR

    # --- seconds <-> beat position ---

    def to_beats(self, time_sec: float) -> float:
        """Beat position of a time."""
        times, index = self._times, self._index
        if time_sec <= times[0]:
            return float(index[0] + (time_sec - times[0]) / (times[1] - times[0]))
        if time_sec >= times[-1]:
            return float(index[-1] + (time_sec - times[-1]) / (times[-1] - times[-2]))
        return float(np.interp(time_sec, times, index))

    def to_sec(self, position: Fraction | float) -> float:
        """Time of a beat position."""
        times, index = self._times, self._index
        p = float(position)
        if p <= index[0]:
            return float(times[0] + (p - index[0]) * (times[1] - times[0]))
        if p >= index[-1]:
            return float(times[-1] + (p - index[-1]) * (times[-1] - times[-2]))
        return float(np.interp(p, index, times))

    # --- bars ---

    def bar_at(self, position: Fraction | float) -> tuple[int, int, int]:
        """(bar number, beat position of its start, beats in it) of the bar a beat position is in."""
        starts, per_bar = self.bar_starts, self.beats_per_bar
        if position < starts[0]:
            number = 1 + floor((position - starts[0]) / per_bar)
            return number, starts[0] + (number - 1) * per_bar, per_bar
        i = bisect_right(starts, position) - 1  # index of the last bar start at or before it
        if i < len(starts) - 1:
            return i + 1, starts[i], starts[i + 1] - starts[i]
        extra = floor((position - starts[-1]) / per_bar)  # bars after the last downbeat
        return len(starts) + extra, starts[-1] + extra * per_bar, per_bar

    def bar_start(self, number: int) -> int:
        """Beat position where bar `number` starts."""
        starts, per_bar = self.bar_starts, self.beats_per_bar
        if number < 1:
            return starts[0] + (number - 1) * per_bar
        if number <= len(starts):
            return starts[number - 1]
        return starts[-1] + (number - len(starts)) * per_bar

    def bar_beats(self, number: int) -> int:
        """Beats in bar `number`."""
        return self.bar_at(self.bar_start(number))[2]

    def position(self, bar: int, beat: Fraction) -> Fraction:
        """Beat position of a place given as bar + beat in the bar."""
        return self.bar_start(bar) + beat
