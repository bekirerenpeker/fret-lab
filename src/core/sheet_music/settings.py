from dataclasses import dataclass, field
from fractions import Fraction

from core.processing.models import ui

AUTO = "Auto"

# how a beat of the rhythm is written: name -> its length in quarter notes
BEAT_UNITS = {"Quarter": Fraction(1), "Eighth": Fraction(1, 2), "Half": Fraction(2), "Dotted quarter": Fraction(3, 2)}

MAJOR_KEYS = ["C", "G", "D", "A", "E", "B", "F#", "C#", "F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb"]
MINOR_KEYS = ["A", "E", "B", "F#", "C#", "G#", "D#", "A#", "D", "G", "C", "F", "Bb", "Eb", "Ab"]
KEYS = [AUTO, *(f"{k} major" for k in MAJOR_KEYS), *(f"{k} minor" for k in MINOR_KEYS)]

BASS_SPLITS = {AUTO: None, "C3": 48, "D3": 50, "E3": 52, "F3": 53, "G3": 55, "A3": 57, "B3": 59, "C4": 60}
AUTO_BASS_SPLIT = {"Guitar": 55, "Piano": 60}  # Auto: G3 on the guitar staff, middle C on the piano

VOICES = ["One", "Two"]
STAFFS = ["Guitar", "Piano"]
FREE_TIME_ROUNDINGS = {"Sixteenths": Fraction(1, 4), "Thirty-seconds": Fraction(1, 8)}  # -> step in quarter notes


@dataclass
class SheetMusicSettings:
    """How the quantized notes are written as a score. The field defaults are the defaults."""

    title: str = field(
        default="",
        metadata=ui("Title", help="Shown at the top of the score. Empty = the track's name."),
    )
    key: str = field(
        default=AUTO,
        metadata=ui(
            "Key",
            choices=KEYS,
            help=(
                "The key signature, which also decides how notes are spelled (F# or Gb). Auto: guessed "
                "from the notes. Pick one if the guess is wrong."
            ),
        ),
    )
    beat_unit: str = field(
        default="Quarter",
        metadata=ui(
            "Beat written as",
            choices=list(BEAT_UNITS),
            help=(
                "Which note one beat of the rhythm is written as. Quarter: 3 beats per bar = 3/4. Eighth: "
                "3/8. Half: 3/2. Dotted quarter: 2 beats = 6/8, 4 beats = 12/8, for music counted in groups "
                "of three (where each beat splits in three)."
            ),
        ),
    )
    tempo: int = field(
        default=0,
        metadata=ui(
            "Tempo (BPM, 0 = auto)",
            min=0,
            max=300,
            step=1,
            help=(
                "The tempo marking, in beats per minute, which is also the speed the score plays at. "
                "0 = the rhythm's typical (median) tempo."
            ),
        ),
    )
    voices: str = field(
        default="One",
        metadata=ui(
            "Voices",
            choices=VOICES,
            help=(
                "Two: bass notes are written as their own voice (stems down) under the melody (stems up), "
                "as guitar music usually is. One: all notes in one voice, notes played together as chords. "
                "Only for the guitar staff."
            ),
        ),
    )
    bass_split: str = field(
        default=AUTO,
        metadata=ui(
            "Bass split",
            choices=list(BASS_SPLITS),
            help=(
                "Notes below this count as bass. Guitar, two voices: the lowest note played at a time goes "
                "to the bass voice if it is below this. Piano: notes below it go to the lower staff. "
                "Auto: G3 for guitar, middle C (C4) for piano."
            ),
        ),
    )
    staff: str = field(
        default="Guitar",
        metadata=ui(
            "Staff",
            choices=STAFFS,
            help=(
                "Guitar: one treble staff written an octave higher than it sounds (the usual guitar staff), "
                "played back with a nylon guitar sound. Piano: treble + bass staff, piano sound."
            ),
        ),
    )
    free_time_rounding: str = field(
        default="Sixteenths",
        metadata=ui(
            "Free-time rounding",
            choices=list(FREE_TIME_ROUNDINGS),
            help=(
                "Notes in free-time regions aren't snapped to the beats, so for the score they are rounded "
                "to this. Sixteenths: easier to read. Thirty-seconds: closer to how it was played."
            ),
        ),
    )

    def beat_ql(self) -> Fraction:
        """One beat in quarter notes."""
        return BEAT_UNITS.get(self.beat_unit, Fraction(1))

    def split_pitch(self) -> int:
        """MIDI pitch notes below which count as bass."""
        return BASS_SPLITS.get(self.bass_split) or AUTO_BASS_SPLIT.get(self.staff, 55)

    def free_step_ql(self) -> Fraction:
        """Free-time rounding step, in quarter notes."""
        return FREE_TIME_ROUNDINGS.get(self.free_time_rounding, Fraction(1, 4))
