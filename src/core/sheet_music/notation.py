"""Quantized notes -> a music21 score (standard notation, no tab).

Positions are counted in beats (the quantized notes' unit) until the very end, where they become quarter
notes (music21's quarterLength): one beat = settings.beat_ql() quarter notes.
"""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

from music21 import (
    chord,
    clef,
    duration,
    instrument,
    key,
    layout,
    metadata,
    meter,
    note,
    pitch,
    stream,
    tempo,
    tie,
)

from core.models.quantized import Quantized
from core.sheet_music.settings import AUTO, SheetMusicSettings

DEFAULT_TEMPO = 120  # if the rhythm can't tell


@dataclass
class _Note:
    start: Fraction  # beats from the first bar's start
    length: Fraction  # beats
    pitch: int
    velocity: float


@dataclass
class _Event:
    """A note or chord in one voice, in quarter notes from the first bar's start."""

    start: Fraction
    length: Fraction
    pitches: list[int]
    velocity: float


def build_score(
    quantized: Quantized,
    settings: SheetMusicSettings,
    *,
    bpm: float | None,
    title: str,
    free_regions: set[str],
) -> stream.Score:
    """The score of the quantized notes. bpm: the rhythm's tempo (used when settings.tempo is 0);
    free_regions: guids of the regions in free time (their notes are rounded, see 4.3 of the plan)."""
    if not quantized.bars:
        raise ValueError("There are no quantized bars")
    beat_ql = settings.beat_ql()

    # ----- bars: start (beats from the first bar) and length -----
    bar_start: dict[int, Fraction] = {}
    position = Fraction(0)
    for bar in quantized.bars:
        bar_start[bar.number] = position
        position += bar.beats
    total = position

    # ----- notes in beats from the first bar (free time rounded) -----
    notes = _notes(quantized, bar_start, total, settings.free_step_ql() / beat_ql, free_regions)

    # ----- the key: picked or guessed, used to spell the pitches -----
    the_key = _key(settings.key, notes)
    spell = _speller(the_key)

    # ----- voices -> events (quarter notes) -----
    split = settings.split_pitch()
    if settings.staff == "Piano":
        upper = [n for n in notes if n.pitch >= split]
        lower = [n for n in notes if n.pitch < split]
        staffs = [[_events(upper, beat_ql)], [_events(lower, beat_ql)]]
    elif settings.voices == "One":
        staffs = [[_events(notes, beat_ql)]]
    else:
        melody, bass = _split_bass(notes, split)
        staffs = [[_events(melody, beat_ql), _events(bass, beat_ql)]]

    # ----- the score -----
    bars = [(bar.number, bar_start[bar.number] * beat_ql, bar.beats) for bar in quantized.bars]
    score = stream.Score()
    score.metadata = metadata.Metadata()
    score.metadata.movementName = title  # only this one: with a work title too, readers show it twice
    score.metadata.composer = ""
    mark = _tempo_mark(settings.tempo or bpm or DEFAULT_TEMPO, beat_ql)

    if settings.staff == "Piano":
        parts = []
        for i, voices in enumerate(staffs):
            part = stream.PartStaff(id=f"P1-Staff{i + 1}")
            if i == 0:
                part.insert(0, instrument.Piano())
            first = clef.TrebleClef() if i == 0 else clef.BassClef()
            _fill_part(part, voices, bars, settings, the_key, spell, first, mark if i == 0 else None)
            parts.append(part)
        for part in parts:
            score.insert(0, part)
        score.insert(0, layout.StaffGroup(parts, name="Piano", abbreviation="Pno.", symbol="brace"))
    else:
        part = stream.Part(id="P1")
        part.partName = "Guitar"
        guitar = instrument.AcousticGuitar()  # MIDI program 24 (0-based) = "Acoustic Guitar (nylon)"
        part.insert(0, guitar)
        _fill_part(part, staffs[0], bars, settings, the_key, spell, clef.Treble8vbClef(), mark)
        score.insert(0, part)

    score.makeNotation(inPlace=True)
    return score


# ---------- notes ----------


def _notes(
    quantized: Quantized,
    bar_start: dict[int, Fraction],
    total: Fraction,
    free_step: Fraction,
    free_regions: set[str],
) -> list[_Note]:
    """The notes in beats from the first bar; free-time notes rounded to free_step (in beats), and notes
    of the same pitch that land on the same spot then merged (the longer one kept)."""
    placed: dict[tuple[Fraction, int], _Note] = {}
    for q in quantized.notes:
        if q.bar not in bar_start:
            continue
        start = bar_start[q.bar] + q.beat
        length = q.length
        if q.region in free_regions:
            end = _round(start + length, free_step)
            start = _round(start, free_step)
            length = max(end - start, free_step)
        start = max(start, Fraction(0))
        length = min(length, total - start)
        if length <= 0:
            continue
        spot = (start, q.pitch)
        if spot in placed and placed[spot].length >= length:
            continue
        placed[spot] = _Note(start, length, q.pitch, q.velocity)
    return sorted(placed.values(), key=lambda n: (n.start, n.pitch))


def _round(value: Fraction, step: Fraction) -> Fraction:
    return round(value / step) * step


def _split_bass(notes: list[_Note], split: int) -> tuple[list[_Note], list[_Note]]:
    """(melody, bass): at each onset, the lowest note goes to the bass if it is below split."""
    by_start: dict[Fraction, list[_Note]] = defaultdict(list)
    for n in notes:
        by_start[n.start].append(n)
    melody, bass = [], []
    for group in by_start.values():
        lowest = min(group, key=lambda n: n.pitch)
        for n in group:
            (bass if n is lowest and n.pitch < split else melody).append(n)
    return melody, bass


def _events(notes: list[_Note], beat_ql: Fraction) -> list[_Event]:
    """One voice's notes -> chords / notes in quarter notes. Notes starting together are one chord; it
    lasts as long as its longest note, but stops where the voice's next note starts."""
    by_start: dict[Fraction, list[_Note]] = defaultdict(list)
    for n in notes:
        by_start[n.start].append(n)
    starts = sorted(by_start)
    events = []
    for i, start in enumerate(starts):
        group = by_start[start]
        length = max(n.length for n in group)
        if i + 1 < len(starts):
            length = min(length, starts[i + 1] - start)
        events.append(
            _Event(
                start * beat_ql,
                length * beat_ql,
                sorted({n.pitch for n in group}),
                max(n.velocity for n in group),
            )
        )
    return events


# ---------- key and spelling ----------


def _key(choice: str, notes: list[_Note]) -> key.Key:
    if choice != AUTO:
        tonic, mode = choice.split(" ")
        return key.Key(tonic.replace("b", "-") if len(tonic) > 1 else tonic, mode)
    if not notes:
        return key.Key("C", "major")
    melody = stream.Stream()
    for n in notes:
        melody.append(note.Note(n.pitch, quarterLength=float(min(n.length, 4))))
    guess = melody.analyze("key")
    return key.Key(guess.tonic.name, guess.mode)


def _speller(the_key: key.Key):
    """MIDI pitch -> music21 Pitch spelled for the key: scale notes as in the key (plus the raised 7th
    in minor), the others with sharps in sharp keys (and C major / A minor), flats in flat keys."""
    names: dict[int, str] = {p.pitchClass: p.name for p in the_key.pitches}
    if the_key.mode == "minor":
        leading = the_key.pitchFromDegree(7).transpose(1)
        names.setdefault(leading.pitchClass, leading.name)
    flats = the_key.sharps < 0

    def spell(midi: int) -> pitch.Pitch:
        p = pitch.Pitch(midi=midi)
        name = names.get(midi % 12)
        if name is None:
            if flats and p.accidental is not None and p.accidental.alter > 0:
                p = p.getEnharmonic()
            return p
        octave = (midi - pitch.Pitch(name + "4").midi) // 12 + 4  # keeps B#3 / Cb5 in the right octave
        return pitch.Pitch(name + str(octave))

    return spell


# ---------- measures ----------


def _time_signature(beats: int, beat_unit: str) -> meter.TimeSignature:
    if beat_unit == "Eighth":
        return meter.TimeSignature(f"{beats}/8")
    if beat_unit == "Half":
        return meter.TimeSignature(f"{beats}/2")
    if beat_unit == "Dotted quarter":
        return meter.TimeSignature(f"{3 * beats}/8")
    return meter.TimeSignature(f"{beats}/4")


def _tempo_mark(bpm: float, beat_ql: Fraction) -> tempo.MetronomeMark:
    return tempo.MetronomeMark(number=round(bpm), referent=duration.Duration(float(beat_ql)))


def _fill_part(
    part: stream.Part,
    voices: list[list[_Event]],
    bars: list[tuple[int, Fraction, int]],
    settings: SheetMusicSettings,
    the_key: key.Key,
    spell,
    first_clef: clef.Clef,
    mark: tempo.MetronomeMark | None,
) -> None:
    """One measure per bar, each voice's events split at the bar lines (tied), gaps filled with rests."""
    beat_ql = settings.beat_ql()
    per_bar = [_cut_at_bars(events, bars, beat_ql) for events in voices]
    two_voices = len(voices) > 1
    last_beats = None
    for b, (number, bar_start, beats) in enumerate(bars):
        measure = stream.Measure(number=number)
        if b == 0:
            measure.insert(0, first_clef)
            measure.insert(0, key.KeySignature(the_key.sharps))
            if mark is not None:
                measure.insert(0, mark)
        if beats != last_beats:
            measure.insert(0, _time_signature(beats, settings.beat_unit))
            last_beats = beats
        bar_length = beats * beat_ql
        present = [v for v, segments in enumerate(per_bar) if v == 0 or segments[b]]
        both = two_voices and len(present) > 1
        for v in present:
            target = stream.Voice(id=str(v + 1)) if both else measure
            _fill_voice(target, per_bar[v][b], bar_length, spell, stem=("up" if v == 0 else "down") if both else None)
            if both:
                measure.insert(0, target)
        part.append(measure)


def _cut_at_bars(
    events: list[_Event], bars: list[tuple[int, Fraction, int]], beat_ql: Fraction
) -> list[list[tuple[Fraction, Fraction, _Event, str | None]]]:
    """Per bar: (offset in the bar, length, event, tie type) pieces; an event crossing bar lines is cut
    into tied pieces."""
    pieces: list[list[tuple[Fraction, Fraction, _Event, str | None]]] = [[] for _ in bars]
    starts = [start for _, start, _ in bars]
    ends = [start + beats * beat_ql for _, start, beats in bars]
    b = 0
    for event in events:
        end = event.start + event.length
        while b < len(bars) and ends[b] <= event.start:
            b += 1
        i = b
        position = event.start
        while i < len(bars) and position < end:
            piece_end = min(end, ends[i])
            first, last = position == event.start, piece_end == end
            kind = None if first and last else "start" if first else "stop" if last else "continue"
            pieces[i].append((position - starts[i], piece_end - position, event, kind))
            position = piece_end
            i += 1
    return pieces


def _fill_voice(target: stream.Stream, pieces, bar_length: Fraction, spell, stem: str | None) -> None:
    position = Fraction(0)
    for offset, length, event, kind in pieces:
        if offset > position:
            target.insert(_ql(position), note.Rest(quarterLength=_ql(offset - position)))
        if len(event.pitches) == 1:
            element = note.Note(spell(event.pitches[0]), quarterLength=_ql(length))
        else:
            element = chord.Chord([spell(p) for p in event.pitches], quarterLength=_ql(length))
        element.volume.velocity = max(1, min(127, round(event.velocity * 127)))
        if kind:
            element.tie = tie.Tie(kind)
        if stem:
            element.stemDirection = stem
        target.insert(_ql(offset), element)
        position = offset + length
    if position < bar_length:
        target.insert(_ql(position), note.Rest(quarterLength=_ql(bar_length - position)))


def _ql(value: Fraction) -> Fraction | float:
    """A length / offset as music21 wants it: an exact fraction, or a float if it is a whole binary one."""
    return float(value) if (value.denominator & (value.denominator - 1)) == 0 else value
