from dataclasses import dataclass, field

from core.processing.models import ui

QUANTIZE_SETTINGS_KEY = "quantize"  # Region.settings["quantize"]

FINEST_GRIDS = {"Whole beat": 1, "Half beat": 2, "Quarter beat": 4}  # name -> steps per beat
FREE_TIME_STEPS = 48  # free time: positions kept on this very fine grid (steps per beat)


@dataclass
class QuantizeSettings:
    """How a region's notes are placed on the beat grid. The field defaults are the defaults."""

    finest_grid: str = field(
        default="Quarter beat",
        metadata=ui(
            "Finest grid",
            choices=list(FINEST_GRIDS),
            help=(
                "The shortest step a note start may land on. Quarter beat: sixteenths when the beat is a "
                "quarter note. Use Half or Whole beat for slow or simple passages, so small timing wobbles "
                "don't turn into fake fast rhythms."
            ),
        ),
    )
    triplets: bool = field(
        default=False,
        metadata=ui(
            "Triplets",
            help=(
                "Also allows thirds of a beat (and sixths, with Quarter beat). Turn it on for music with "
                "triplets or swing. Each beat still uses one grid: the coarsest one that fits all its notes."
            ),
        ),
    )
    smart: bool = field(
        default=True,
        metadata=ui(
            "Smart snapping",
            help=(
                "Snaps each attack (notes struck together) on its own, looking at the notes around it, how "
                "loose the playing is overall and bars that repeat: a beat can hold plain half-beat notes and "
                "two sixteenths at once, and a chord with its bass played a bit early stays one chord. Turn "
                "it off to use one grid per beat (the coarsest that fits all its notes within the tolerance)."
            ),
        ),
    )
    snap_tolerance: float = field(
        default=10.0,
        metadata=ui(
            "Snap tolerance (% of a beat)",
            min=1,
            max=25,
            step=1,
            help=(
                "How strongly coarser points (whole, half beat, ...) are preferred. Higher: simpler rhythms, "
                "but notes may be moved further. Lower: follows the timing more closely, but may pick finer "
                "points than the music has. Without smart snapping: how close all notes of a beat must be to "
                "a coarser grid for that grid to be used."
            ),
        ),
    )
    free_time: bool = field(
        default=False,
        metadata=ui(
            "Free time",
            help=(
                "Doesn't snap notes in this region: keeps them where they were played (on a very fine "
                "grid). For rubato or free passages where the beats don't really fit."
            ),
        ),
    )

    def divisions(self) -> list[int]:
        """Allowed subdivisions of a beat (steps per beat), coarsest first."""
        if self.free_time:
            return [FREE_TIME_STEPS]
        finest = FINEST_GRIDS.get(self.finest_grid, 4)
        options = [d for d in (1, 2, 4) if d <= finest]
        if self.triplets:
            options += [3] + ([6] if finest >= 4 else [])
        return sorted(options)

    def tolerance(self) -> float:
        """Snap tolerance in beats."""
        return self.snap_tolerance / 100
