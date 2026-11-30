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


KONG_SETTINGS_KEY = "notes_kong"  # Region.settings["notes_kong"]


@dataclass
class KongNoteSettings(GapsNoteSettings):
    """How a region turns the Kong piano model's output into notes: the same picking as GAPS (same network),
    with the piano's whole range. The thresholds are the model authors' own."""

    min_freq_hz: int = field(
        default=25,
        metadata=ui(
            "Lowest frequency (Hz)",
            min=25,
            max=1000,
            step=5,
            help="Pitches below this are ignored. 25 Hz keeps the whole piano (lowest key A0 = 27.5 Hz).",
        ),
    )
    max_freq_hz: int = field(
        default=4200,
        metadata=ui(
            "Highest frequency (Hz)",
            min=200,
            max=4200,
            step=10,
            help="Pitches above this are ignored. 4200 Hz keeps the whole piano (highest key C8 = 4186 Hz).",
        ),
    )


CREPE_SETTINGS_KEY = "notes_crepe"  # Region.settings["notes_crepe"]


@dataclass
class CrepeGenerationSettings:
    """How the CREPE melody model runs (the "Calculate notes" dialog)."""

    model: str = field(
        default="full",
        metadata=ui(
            "Model size",
            choices=["full", "tiny"],
            help="full: the most accurate. tiny: much smaller and faster, a bit less exact on hard passages.",
        ),
    )
    smooth_pitch: bool = field(
        default=True,
        metadata=ui(
            "Smooth pitch (Viterbi)",
            help=(
                "Follows the pitch as one connected line, so it doesn't jump an octave for a frame or two. "
                "Turn off only for very jumpy melodies where it lags behind quick leaps."
            ),
        ),
    )


@dataclass
class CrepeNoteSettings:
    """How a region turns the CREPE melody model's output (pitch + confidence + loudness) into notes."""

    confidence_threshold: float = field(
        default=0.3,
        metadata=ui(
            "Confidence threshold",
            min=0.05,
            max=0.95,
            step=0.05,
            help=(
                "How sure the model must be that there is a clear pitch. Lower: also soft or breathy "
                "notes and note tails, but noise can become notes. Higher: only clear notes."
            ),
        ),
    )
    split_cents: int = field(
        default=60,
        metadata=ui(
            "New note after (cents)",
            min=30,
            max=150,
            step=5,
            help=(
                "How far the pitch must move from a note (100 cents = one semitone) to start a new note. "
                "Lower: catches small steps and slides note by note. Higher: vibrato and bends stay one note."
            ),
        ),
    )
    attack_db: float = field(
        default=6.0,
        metadata=ui(
            "Split on attacks (dB, 0 = off)",
            min=0.0,
            max=24.0,
            step=1.0,
            help=(
                "Starts a new note where the sound gets this much louder suddenly, so the same note played "
                "twice doesn't become one long note. Lower splits more (also on swells); 0 never splits."
            ),
        ),
    )
    smoothing_ms: int = field(
        default=50,
        metadata=ui(
            "Pitch smoothing (ms)",
            min=0,
            max=200,
            step=10,
            help=(
                "Evens out the pitch over this time before cutting notes. Higher: fewer short wobble notes, "
                "but fast runs can blur. 0 = off."
            ),
        ),
    )
    min_note_ms: int = field(
        default=60,
        metadata=ui(
            "Min note length (ms)",
            min=0,
            max=500,
            step=10,
            help="Notes shorter than this are thrown away (slides, blips between notes).",
        ),
    )
    min_freq_hz: int = field(
        default=40,
        metadata=ui("Lowest frequency (Hz)", min=32, max=1000, step=5, help="Pitches below this are ignored."),
    )
    max_freq_hz: int = field(
        default=2000,
        metadata=ui("Highest frequency (Hz)", min=200, max=2000, step=10, help="Pitches above this are ignored."),
    )


@dataclass
class NoteListSettings:
    """How a region filters the notes of a model that writes notes itself (MT3 family). Each model keeps
    its own (Region.settings["notes_<model id>"])."""

    min_note_ms: int = field(
        default=0,
        metadata=ui(
            "Min note length (ms)",
            min=0,
            max=500,
            step=10,
            help="Notes shorter than this are thrown away (0 = keep all). Raise it to remove short blips.",
        ),
    )
    min_freq_hz: int = field(
        default=25,
        metadata=ui(
            "Lowest frequency (Hz)",
            min=25,
            max=1000,
            step=5,
            help="Pitches below this are ignored (drums are never filtered by pitch).",
        ),
    )
    max_freq_hz: int = field(
        default=4200,
        metadata=ui(
            "Highest frequency (Hz)",
            min=200,
            max=4200,
            step=10,
            help="Pitches above this are ignored (drums are never filtered by pitch).",
        ),
    )


# "Instruments to expect" choices -> MuScriptor's instrument groups (None = any)
MUSCRIPTOR_EXPECT: dict[str, list[str] | None] = {
    "Any": None,
    "Guitars": ["acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar"],
    "Guitars + bass": [
        "acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar", "acoustic_bass", "electric_bass",
    ],
    "Guitars + voice": ["acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar", "voice"],
    "Guitars + bass + drums": [
        "acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar", "acoustic_bass", "electric_bass",
        "drums",
    ],
    "Piano": ["acoustic_piano", "electric_piano"],
    "Piano + voice": ["acoustic_piano", "electric_piano", "voice"],
}  # fmt: skip


@dataclass
class MuscriptorGenerationSettings:
    """How MuScriptor runs (the "Calculate notes" dialog)."""

    size: str = field(
        default="medium",
        metadata=ui(
            "Model size",
            choices=["small", "medium", "large"],
            help=(
                "Which installed size to use (Models…). small: fastest. medium: what its authors recommend. "
                "large: the most accurate, much slower and needs a lot of GPU memory."
            ),
        ),
    )
    instruments: str = field(
        default="Any",
        metadata=ui(
            "Instruments to expect",
            choices=list(MUSCRIPTOR_EXPECT),
            help=(
                "Any: it writes whatever instruments it hears. A choice here is a hard limit: it can only "
                "write notes for those instruments, so nothing gets mislabelled as something that isn't "
                "playing (e.g. guitar heard as piano)."
            ),
        ),
    )


HFT_SETTINGS_KEY = "notes_hft"  # Region.settings["notes_hft"]


def _threshold(label: str, help: str):
    return field(default=0.5, metadata=ui(label, min=0.05, max=0.95, step=0.05, help=help))


@dataclass
class HftNoteSettings(KongNoteSettings):
    """How a region turns hFT-Transformer's output into notes: the same picking as GAPS / Kong, with its
    authors' thresholds (0.5) and the piano's whole range."""

    onset_threshold: float = _threshold(
        "Onset threshold",
        "How sure the model must be that a note STARTS here. Lower: catches soft notes, but adds false "
        "starts. Higher: only clear attacks.",
    )
    offset_threshold: float = _threshold(
        "Offset threshold",
        "How sure the model must be that a note ENDS here (key released / damped). Lower: notes end at "
        "weaker signs, so they come out shorter.",
    )
    frame_threshold: float = _threshold(
        "Frame threshold",
        "How sure the model must be that a note is STILL SOUNDING: a note ends when it drops below this. "
        "Lower: longer notes. Higher: shorter notes.",
    )
