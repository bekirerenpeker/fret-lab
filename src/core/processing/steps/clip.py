from dataclasses import dataclass, field

import numpy as np

from core.processing.models import StepOutput, ui


def parse_time(text: str) -> float | None:
    """ "m:ss.sss" (also ":30", "2:", or plain seconds like "75.5") -> seconds. None if invalid."""
    text = text.strip()
    if not text:
        return None
    minutes, _, seconds = text.rpartition(":")
    try:
        total = float(minutes or 0) * 60 + float(seconds or 0)
    except ValueError:
        return None
    return total if total >= 0 else None


def clip_window(settings: "ClipSettings") -> tuple[float, float | None]:
    """(start, end) in seconds; end None = until the end. Raises ValueError on bad input."""
    start = parse_time(settings.start) if settings.start.strip() else 0.0
    if start is None:
        raise ValueError(f'Clip: start "{settings.start}" is not a time like 1:23.500')
    end = parse_time(settings.end) if settings.end.strip() else None
    if settings.end.strip() and end is None:
        raise ValueError(f'Clip: end "{settings.end}" is not a time like 1:23.500')
    if end is not None and end <= start:
        raise ValueError("Clip: the end must be after the start")
    return start, end


@dataclass
class ClipSettings:
    start: str = field(
        default="0:00.000",
        metadata=ui(
            "Start (m:ss.sss)",
            help="Where the kept part starts: 1:23.500, :30 (30 s) or plain seconds like 75.5. "
            "Find the spot with the player above.",
        ),
    )
    end: str = field(
        default="",
        metadata=ui(
            "End (m:ss.sss, empty = until the end)",
            help="Where the kept part ends, written the same way. Leave it empty to keep everything "
            "until the end of the song.",
        ),
    )


def clip(samples: np.ndarray, sample_rate: int, settings: ClipSettings) -> list[StepOutput]:
    """Keep only start..end of the audio."""
    start, end = clip_window(settings)
    first = round(start * sample_rate)
    if first >= len(samples):
        raise ValueError("Clip: the start is after the end of the track")
    last = len(samples) if end is None else min(len(samples), round(end * sample_rate))
    return [StepOutput(samples[first:last].copy())]
