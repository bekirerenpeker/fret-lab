from dataclasses import dataclass, field

from core.processing.models import ui

NOTES_SETTINGS_KEY = "notes"  # Region.settings["notes"]


@dataclass
class NoteSettings:
    """How a region turns the raw model output into notes. The field defaults are the defaults."""

    onset_threshold: float = field(
        default=0.5,
        metadata=ui(
            "Onset threshold",
            min=0.05,
            max=0.95,
            step=0.05,
            help=(
                "How sure the model must be that a note STARTS here. "
                "Lower: catches soft notes, quiet picking and fast runs, but adds false notes. "
                "Higher: only clear, strong attacks, so cleaner but soft notes get lost. "
                "Try 0.3-0.4 for soft or fast passages, 0.6-0.7 for noisy or reverby ones."
            ),
        ),
    )
    frame_threshold: float = field(
        default=0.3,
        metadata=ui(
            "Frame threshold",
            min=0.05,
            max=0.95,
            step=0.05,
            help=(
                "How sure the model must be that a note is STILL SOUNDING: decides where notes end. "
                "Lower: longer notes, ringing strings and reverb tails are kept (can merge into one long note). "
                "Higher: shorter, cleaner notes, but long notes may end too early or break into pieces."
            ),
        ),
    )
    min_note_ms: int = field(
        default=58,
        metadata=ui(
            "Min note length (ms)",
            min=10,
            max=500,
            step=2,
            help=(
                "Notes shorter than this are thrown away. "
                "Lower: keeps very fast notes (picado, tremolo, rasgueado hits) but also short blips. "
                "Higher (80-130): removes clicks and fragments; good for slow pieces. "
                "Basic Pitch's own default is 128 ms, which loses fast runs."
            ),
        ),
    )
    min_freq_hz: int = field(
        default=80,
        metadata=ui(
            "Lowest frequency (Hz)",
            min=30,
            max=1000,
            step=5,
            help=(
                "Pitches below this are ignored. 80 Hz is just under the low E string (82 Hz). "
                "Lower it for drop tunings or bass; raise it to drop rumble, or low notes that bled "
                "in from other instruments."
            ),
        ),
    )
    max_freq_hz: int = field(
        default=1350,
        metadata=ui(
            "Highest frequency (Hz)",
            min=200,
            max=4200,
            step=10,
            help=(
                "Pitches above this are ignored. 1350 Hz is just above the 24th fret of the high E "
                "string (1319 Hz). Lower it to remove overtones and squeaks that show up as high false "
                "notes; raise it for other instruments."
            ),
        ),
    )
    melodia_trick: bool = field(
        default=True,
        metadata=ui(
            "Melodia trick",
            help=(
                "Also builds notes out of sound that had no clear start, which recovers legato notes "
                "(hammer-ons, pull-offs, slides) that have no new pick attack. "
                "It also adds some false notes from ringing strings and overtones: turn it off for "
                "strummed or very percussive parts, or when you see many extra notes."
            ),
        ),
    )
