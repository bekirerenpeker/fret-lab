from dataclasses import dataclass, field

from core.processing.models import ui

BEATS_PER_BAR_AUTO = "Auto (3 or 4)"
BEATS_PER_BAR_CHOICES = [BEATS_PER_BAR_AUTO, "2", "3", "4", "5", "6", "7"]

# how freely the tempo may change from beat to beat (madmom's transition_lambda: higher = steadier)
TEMPO_CHANGES = {"Free": 10.0, "Normal": 100.0, "Steady": 1000.0, "Constant": 10000.0}


@dataclass
class RhythmSettings:
    """How the beats and bars of a track are found. The field defaults are the defaults."""

    steady_tempo: bool = field(
        default=True,
        metadata=ui(
            "Steady tempo",
            help=(
                "Fits the beats to a tempo that only changes gradually, with the same number of beats in "
                "every bar (the settings below). Turn it off for the beat tracker's raw output: it follows "
                "every rubato, but bars come out uneven and the tempo can jump to double or half."
            ),
        ),
    )
    beats_per_bar: str = field(
        default=BEATS_PER_BAR_AUTO,
        metadata=ui(
            "Beats per bar",
            choices=BEATS_PER_BAR_CHOICES,
            help=(
                "The time signature's top number (3 for 3/4, 4 for 4/4, 6 for 6/8 counted in eighths). "
                "Auto picks 3 or 4, whichever fits better. Set it if you know it, or if Auto picks wrong. "
                "Needs Steady tempo."
            ),
        ),
    )
    min_bpm: float = field(
        default=55.0,
        metadata=ui(
            "Min BPM",
            min=20,
            max=300,
            step=1,
            help=(
                "The slowest tempo allowed. With Max BPM this picks which level is counted as the beat: "
                "if you know the tempo, put the range around it (e.g. 95-115 for about 105). If the "
                "beats come out at half the tempo you expect, raise this. Needs Steady tempo."
            ),
        ),
    )
    max_bpm: float = field(
        default=215.0,
        metadata=ui(
            "Max BPM",
            min=20,
            max=300,
            step=1,
            help=(
                "The fastest tempo allowed. If the beats come out at double the tempo you expect "
                "(every eighth note counted), lower this. Needs Steady tempo."
            ),
        ),
    )
    tempo_changes: str = field(
        default="Normal",
        metadata=ui(
            "Tempo changes",
            choices=list(TEMPO_CHANGES),
            help=(
                "How freely the tempo may change. Free: follows rubato and slow-downs closely, but may "
                "wander. Normal: good for most music. Steady: small changes only. Constant: one tempo "
                "for the whole song, for music played to a click; it can lock onto a wrong tempo if "
                "the song does change. Needs Steady tempo."
            ),
        ),
    )

    def beats_per_bar_options(self) -> list[int]:
        """The bar lengths the steady-tempo step may pick from."""
        if self.beats_per_bar == BEATS_PER_BAR_AUTO:
            return [3, 4]
        return [int(self.beats_per_bar)]

    def bpm_range(self) -> tuple[float, float]:
        """(min, max) in order, at least 1 BPM apart (the two fields can be typed in any order)."""
        low, high = sorted((self.min_bpm, self.max_bpm))
        return low, max(high, low + 1)
