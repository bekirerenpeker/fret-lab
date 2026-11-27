from dataclasses import dataclass, field

from core.processing.models import ui
from core.sheet_music.settings import AUTO, KEYS, SheetMusicSettings


@dataclass
class TabSettings:
    """How the fretting is written as a tab ("Generate tab…"). The field defaults are the defaults. The
    rest (voices, bass split, beat unit, free-time rounding) comes from the notation settings the fretting
    was calculated with."""

    title: str = field(
        default="",
        metadata=ui("Title", help="Shown at the top of the tab. Empty = the track's name."),
    )
    key: str = field(
        default=AUTO,
        metadata=ui(
            "Key",
            choices=KEYS,
            help=(
                "The key signature of the notation staff, which also decides how notes are spelled (F# or "
                "Gb). Auto: guessed from the notes. Pick one if the guess is wrong."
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
                "The tempo marking, in beats per minute, which is also the speed the tab plays at. "
                "0 = the rhythm's typical (median) tempo."
            ),
        ),
    )

    @classmethod
    def from_sheet_music(cls, settings: SheetMusicSettings) -> "TabSettings":
        """The first values: what the sheet music was last generated with."""
        return cls(title=settings.title, key=settings.key, tempo=settings.tempo)
