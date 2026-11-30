"""Rhythm + lead: for strummed songs, the chords (rhythm guitar) apart from the line played over them (lead).

1. Strums: spots (bar + beat) where at least `min_strum` notes start.
2. Chord stretches: consecutive strums that share most of their pitches (at least 60 % of the smaller set, at
   most 4 beats apart) are one stretch; its chord = the pitches in at least half of its strums.
3. In a strum: the chord's pitches and the notes below the chord are rhythm, unless a chord pitch is held at
   least twice as long as the strum's typical chord note (then lead). Everything else is lead.
4. Off the strums (fewer notes, under the last strum's chord): notes below the chord are rhythm (the
   guitarist's own bass notes); a chord pitch is rhythm when the bars around it (2 before, 2 after) strum on
   the same beat in at least half of them (a strum the transcription only half heard). The rest is lead.

Fingerstyle pieces split into nonsense (no clear strums), so it is not the default.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction

from core.models.quantized import PartNotes, QuantizedPart
from core.models.rhythm import Rhythm
from core.processing.models import ui

SHARED = 0.6  # a strum belongs to the stretch if it shares this much of the smaller pitch set
MAX_GAP_BEATS = 4  # ... and starts at most this many beats after the stretch's last strum
CHORD_SHARE = 0.5  # a pitch is the chord's if it is in at least this share of the stretch's strums
HELD = 2  # a chord pitch held this many times the strum's typical length is lead
NEAR_BARS = 2  # bars before / after looked at for the strum pattern
PATTERN_SHARE = 0.5  # share of those bars strumming on the same beat for a partial strum


@dataclass
class RhythmLeadSettings:
    min_strum: int = field(
        default=3,
        metadata=ui(
            "Minimum notes in a strum",
            min=2,
            max=6,
            step=1,
            help=(
                "How many notes must start together to count as a strummed chord. Lower it if the chords are "
                "thin (2-note power chords), raise it if lead double stops end up as rhythm."
            ),
        ),
    )


def split_rhythm_lead(quantized: PartNotes, rhythm: Rhythm, settings: RhythmLeadSettings) -> list[QuantizedPart]:
    notes = quantized.notes
    offsets: dict[int, Fraction] = {}
    position = Fraction(0)
    for bar in quantized.bars:
        offsets[bar.number] = position
        position += bar.beats

    at: dict[Fraction, list[int]] = defaultdict(list)  # spot -> its notes
    for i, n in enumerate(notes):
        at[offsets.get(n.bar, Fraction(0)) + n.beat].append(i)
    spots = sorted(at)
    strums = [s for s in spots if len(at[s]) >= settings.min_strum]

    # chord stretches
    stretches: list[list[tuple[Fraction, set[int]]]] = []
    for s in strums:
        pitches = {notes[i].pitch for i in at[s]}
        if stretches:
            last = stretches[-1]
            count = Counter(p for _, ps in last for p in ps)
            chord = {p for p, k in count.items() if k >= CHORD_SHARE * len(last)}
            close = s - last[-1][0] <= MAX_GAP_BEATS
            if close and len(pitches & chord) >= SHARED * min(len(chord), len(pitches)):
                last.append((s, pitches))
                continue
        stretches.append([(s, pitches)])

    rhythm_notes = [False] * len(notes)
    chord_at: dict[Fraction, set[int]] = {}  # strum -> its stretch's chord
    for stretch in stretches:
        count = Counter(p for _, ps in stretch for p in ps)
        chord = {p for p, k in count.items() if k >= CHORD_SHARE * len(stretch)} if len(stretch) > 1 else stretch[0][1]
        for s, _ in stretch:
            chord_at[s] = chord
            in_chord = [i for i in at[s] if notes[i].pitch in chord]
            lengths = sorted(notes[i].length for i in in_chord)
            typical = lengths[len(lengths) // 2] if lengths else Fraction(0)
            for i in in_chord:
                if notes[i].length <= HELD * typical:
                    rhythm_notes[i] = True
            if chord:
                for i in at[s]:
                    if notes[i].pitch < min(chord):
                        rhythm_notes[i] = True

    # the strum pattern: which beats of each bar are strummed
    strummed: dict[int, set[Fraction]] = defaultdict(set)
    for s in strums:
        first = notes[at[s][0]]
        strummed[first.bar].add(first.beat)
    last_strum: Fraction | None = None
    strum_set = set(strums)
    for s in spots:
        if s in strum_set:
            last_strum = s
            continue
        if last_strum is None:
            continue
        chord = chord_at[last_strum]
        if not chord:
            continue
        first = notes[at[s][0]]
        near = [b for b in range(first.bar - NEAR_BARS, first.bar + NEAR_BARS + 1) if b != first.bar and b in strummed]
        likely = sum(first.beat in strummed[b] for b in near) / len(near) if near else 0
        for i in at[s]:
            pitch = notes[i].pitch
            if pitch < min(chord) or (pitch in chord and likely >= PATTERN_SHARE):
                rhythm_notes[i] = True

    return [
        QuantizedPart("rhythm", "Rhythm", notes=[n for n, r in zip(notes, rhythm_notes) if r]),
        QuantizedPart("lead", "Lead", notes=[n for n, r in zip(notes, rhythm_notes) if not r]),
    ]
