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
    split_threshold: float = field(
        default=0.0,
        metadata=ui(
            "Split threshold (0 = off)",
            min=0.0,
            max=0.95,
            step=0.05,
            help=(
                "Cuts a note where the same pitch is plucked again, if that re-pluck's start is at least "
                "this sure. It only splits notes that are already there, never adds new ones elsewhere. "
                "Fixes fast repeated notes that merged into one long note. Keep it below the onset "
                "threshold (0.2-0.3 is a good start); lower splits more, also at false starts."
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
    gap_tolerance_ms: int = field(
        default=128,
        metadata=ui(
            "Gap tolerance (ms)",
            min=12,
            max=300,
            step=2,
            help=(
                "How long the sound may drop below the frame threshold before a note counts as ended. "
                "A note keeps going through shorter dips. Lower (30-50): fast notes stop bridging into "
                "each other, but ringing notes may break up. 128 is Basic Pitch's own value."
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
        default=False,
        metadata=ui(
            "Melodia trick",
            help=(
                "Also builds notes out of sound that had no clear start, which recovers legato notes "
                "(hammer-ons, pull-offs, slides) that have no new pick attack. "
                "It also adds many false notes from ringing strings and overtones, so it's off by default: "
                "turn it on for slow, legato parts where notes are missing."
            ),
        ),
    )
    inferred_onsets: bool = field(
        default=True,
        metadata=ui(
            "Inferred onsets",
            help=(
                "Besides the model's own start signal, also treats a sudden jump in loudness of a pitch as "
                "a note start. Helps catch re-plucks and notes the model was unsure about; turn it off for "
                "stricter starts (fewer false notes, but some real ones may merge or go missing)."
            ),
        ),
    )
    block_neighbors: bool = field(
        default=True,
        metadata=ui(
            "Block neighbor semitones",
            help=(
                "While a note sounds, the semitones directly above and below it can't start their own note. "
                "Stops one note showing up as a cluster of neighbouring pitches. Turn it off for trills or "
                "close chromatic notes played together, which it can hide."
            ),
        ),
    )


GAPS_SETTINGS_KEY = "notes_gaps"  # Region.settings["notes_gaps"]: kept apart, so switching models keeps both


@dataclass
class GapsNoteSettings:
    """How a region turns the GAPS guitar model's output into notes. The field defaults are the defaults
    (the thresholds are the model authors' own)."""

    onset_threshold: float = field(
        default=0.3,
        metadata=ui(
            "Onset threshold",
            min=0.05,
            max=0.95,
            step=0.05,
            help=(
                "How sure the model must be that a note STARTS here. "
                "Lower: catches soft notes and fast repeated notes, but adds false starts. "
                "Higher: only clear attacks, so fewer ghost notes, but soft or fast notes may go missing."
            ),
        ),
    )
    offset_threshold: float = field(
        default=0.3,
        metadata=ui(
            "Offset threshold",
            min=0.05,
            max=0.95,
            step=0.05,
            help=(
                "How sure the model must be that a note ENDS here (the string is stopped or damped). "
                "Lower: notes end at weaker signs of being stopped, so they come out shorter. "
                "Higher: notes mostly end where their sound fades (see Frame threshold)."
            ),
        ),
    )
    frame_threshold: float = field(
        default=0.1,
        metadata=ui(
            "Frame threshold",
            min=0.05,
            max=0.95,
            step=0.05,
            help=(
                "How sure the model must be that a note is STILL SOUNDING: a note ends when it drops to this. "
                "Lower: longer notes, ringing strings are kept. Higher: shorter notes that end sooner."
            ),
        ),
    )
    min_note_ms: int = field(
        default=0,
        metadata=ui(
            "Min note length (ms)",
            min=0,
            max=500,
            step=2,
            help=(
                "Notes shorter than this are thrown away (0 = keep all, like the original model). "
                "Raise it (30-80) to remove clicks and short blips; too high also removes fast notes."
            ),
        ),
    )
    min_freq_hz: int = field(
        default=80,
        metadata=ui(
            "Lowest frequency (Hz)",
            min=25,
            max=1000,
            step=5,
            help=(
                "Pitches below this are ignored. 80 Hz is just under the low E string (82 Hz). "
                "Lower it for drop tunings."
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
                "Pitches above this are ignored. 1350 Hz is just above the 24th fret of the high E string "
                "(1319 Hz): anything higher is an overtone or a squeak, not a played note."
            ),
        ),
    )
