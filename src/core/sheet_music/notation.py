"""Quantized notes -> a music21 score: standard notation, or (with a fretting) a tab with the string and fret
of every note.

Positions are counted in beats (the quantized notes' unit) until the very end, where they become quarter
notes (music21's quarterLength): one beat = settings.beat_ql() quarter notes.
"""

from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction

from music21 import (
    articulations,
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

from core.fretting.tunings import BASS_STRING_COUNTS
from core.models.fretting import Fretting
from core.models.quantized import PartNotes, QuantizedNote
from core.sheet_music.settings import AUTO, SheetMusicSettings

DEFAULT_TEMPO = 120  # if the rhythm can't tell

# a note's string and fret travel through music21 as a fingering with this text ("tab:<string>:<fret>", plus
# ":h" for a natural harmonic, fret = its node; ":a" for a fretted harmonic, written at the fretted pitch; ":lh" /
# ":lp" / ":ls" for a hammer-on / pull-off / slide from the note before on its string):
# music21 only writes per-note fingerings inside chords (not strings / frets); core/tab/musicxml.py turns
# them into <string> / <fret> after the export
TAB_MARK = "tab:"
HARMONIC_NATURAL = "h"
HARMONIC_FRETTED = "a"
LEGATO_MARK = "l"  # + "h" / "p" / "s": reached from the note before on its string (FrettedNote.legato)


VOICE_MELODY = "melody"  # guitar staff: the upper voice (or the only one); piano: the upper staff
VOICE_BASS = "bass"  # guitar staff: the bass voice; piano: the lower staff


@dataclass
class ScoreNote:
    """A note as the score writes it (free time rounded, merged), with the quantized note it came from."""

    start: Fraction  # beats from the first bar's start
    length: Fraction  # beats
    pitch: int
    velocity: float
    voice: str  # VOICE_MELODY / VOICE_BASS
    source: QuantizedNote


@dataclass
class _Event:
    """A note or chord in one voice, in quarter notes from the first bar's start."""

    start: Fraction
    length: Fraction
    pitches: list[int]
    velocity: float
    frets: list[tuple[int, int, str, str]] | None = None  # (string, fret, HARMONIC_* or "", legato or "") per pitch, tabs only
    stroke: str | None = None  # "down" / "up": a strum's stroke direction


def build_score(
    quantized: PartNotes,
    settings: SheetMusicSettings,
    *,
    bpm: float | None,
    title: str,
    free_regions: set[str],
    fretting: Fretting | None = None,
) -> stream.Score:
    """The score of the quantized notes. bpm: the rhythm's tempo (used when settings.tempo is 0);
    free_regions: guids of the regions in free time (their notes are rounded, see 4.3 of the plan).

    With a fretting it is a tab: one staff (the piano staff isn't used), written from the fretting's own notes
    (as it placed them: transposed / moved into range, the left-out ones dropped), each with its string and
    fret (see TAB_MARK); voices by settings.voices; guitar or bass by the number of strings."""
    if not quantized.bars:
        raise ValueError("There are no quantized bars")
    beat_ql = settings.beat_ql()
    bar_start = bar_starts(quantized)
    frets: dict[tuple[Fraction, int], tuple[int, int, str, str]] | None = None
    if fretting is not None:
        frets = {}
        notes = []
        for f in fretting.notes:
            if f.bar not in bar_start:
                continue
            start = bar_start[f.bar] + f.beat
            kind = HARMONIC_NATURAL if f.harmonic is not None else HARMONIC_FRETTED if f.artificial else ""
            pitch = f.pitch - 12 if f.artificial else f.pitch  # a fretted harmonic: written where it is fretted
            frets[(start, pitch)] = (f.string, f.fret, kind, f.legato or "")
            source = QuantizedNote(f.bar, f.beat, f.length, pitch, f.velocity, f.region, f.stroke, f.stroke_sure)
            notes.append(ScoreNote(start, f.length, pitch, f.velocity, VOICE_MELODY, source))
        notes.sort(key=lambda n: (n.start, n.pitch))
        _set_voices(notes, replace(settings, staff="Guitar"))
    else:
        notes = score_notes(quantized, settings, free_regions)

    # ----- the key: picked or guessed, used to spell the pitches -----
    the_key = _key(settings.key, notes)
    spell = _speller(the_key)

    # ----- voices -> events (quarter notes) -----
    melody = [n for n in notes if n.voice == VOICE_MELODY]
    bass = [n for n in notes if n.voice == VOICE_BASS]
    piano = settings.staff == "Piano" and fretting is None
    if piano:
        staffs = [[_events(melody, beat_ql)], [_events(bass, beat_ql)]]
    elif settings.voices == "One" or (settings.staff == "Piano" and fretting is not None):
        staffs = [[_events(notes, beat_ql, frets)]]  # a tab of piano-staff notes: one voice
    else:
        staffs = [[_events(melody, beat_ql, frets), _events(bass, beat_ql, frets)]]

    # ----- the score -----
    bars = [(bar.number, bar_start[bar.number] * beat_ql, bar.beats) for bar in quantized.bars]
    score = stream.Score()
    score.metadata = metadata.Metadata()
    score.metadata.movementName = title  # only this one: with a work title too, readers show it twice
    score.metadata.composer = ""
    mark = _tempo_mark(settings.tempo or bpm or DEFAULT_TEMPO, beat_ql)

    if piano:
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
    elif fretting is not None and fretting.setup.strings in BASS_STRING_COUNTS:
        part = stream.Part(id="P1")
        part.partName = "Bass"
        part.insert(0, instrument.ElectricBass())  # MIDI program 33 (0-based) = "Electric Bass (finger)"
        _fill_part(part, staffs[0], bars, settings, the_key, spell, clef.Bass8vbClef(), mark)
        score.insert(0, part)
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


def bar_starts(quantized: PartNotes) -> dict[int, Fraction]:
    """Bar number -> where it starts, in beats from the first bar's start."""
    starts: dict[int, Fraction] = {}
    position = Fraction(0)
    for bar in quantized.bars:
        starts[bar.number] = position
        position += bar.beats
    return starts


def score_notes(quantized: PartNotes, settings: SheetMusicSettings, free_regions: set[str]) -> list[ScoreNote]:
    """The notes the score writes, sorted by start and pitch, each with its voice and source note.

    Free-time notes (free_regions: guids of the regions in free time) are rounded to the free-time step, and
    notes of the same pitch that land on the same spot then merged (the longer one kept). Voices: piano, the
    notes below the bass split are the lower staff (VOICE_BASS); one voice, all melody; two voices, at each
    onset the lowest note is bass if it is below the split.
    """
    if not quantized.bars:
        return []
    starts = bar_starts(quantized)
    total = sum((Fraction(bar.beats) for bar in quantized.bars), Fraction(0))
    free_step = settings.free_step_ql() / settings.beat_ql()
    placed: dict[tuple[Fraction, int], ScoreNote] = {}
    for q in quantized.notes:
        if q.bar not in starts:
            continue
        start = starts[q.bar] + q.beat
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
        placed[spot] = ScoreNote(start, length, q.pitch, q.velocity, VOICE_MELODY, q)
    notes = sorted(placed.values(), key=lambda n: (n.start, n.pitch))
    _set_voices(notes, settings)
    return notes


def _set_voices(notes: list[ScoreNote], settings: SheetMusicSettings) -> None:
    """Each note's voice (see score_notes); notes sorted by start."""
    split = settings.split_pitch()
    if settings.staff == "Piano":
        for n in notes:
            n.voice = VOICE_BASS if n.pitch < split else VOICE_MELODY
    elif settings.voices != "One":
        by_start: dict[Fraction, list[ScoreNote]] = defaultdict(list)
        for n in notes:
            by_start[n.start].append(n)
        for group in by_start.values():
            lowest = min(group, key=lambda n: n.pitch)
            if lowest.pitch < split:
                lowest.voice = VOICE_BASS


def _round(value: Fraction, step: Fraction) -> Fraction:
    return round(value / step) * step


def _events(
    notes: list[ScoreNote], beat_ql: Fraction, frets: dict[tuple[Fraction, int], tuple[int, int, str, str]] | None = None
) -> list[_Event]:
    """One voice's notes -> chords / notes in quarter notes. Notes starting together are one chord; it
    lasts as long as its longest note, but stops where the voice's next note starts. frets: (start, pitch)
    -> (string, fret, harmonic kind, legato), for a tab."""
    by_start: dict[Fraction, list[ScoreNote]] = defaultdict(list)
    for n in notes:
        by_start[n.start].append(n)
    starts = sorted(by_start)
    events = []
    for i, start in enumerate(starts):
        group = by_start[start]
        length = max(n.length for n in group)
        if i + 1 < len(starts):
            length = min(length, starts[i + 1] - start)
        pitches = sorted({n.pitch for n in group})
        events.append(
            _Event(
                start * beat_ql,
                length * beat_ql,
                pitches,
                max(n.velocity for n in group),
                [frets[(start, p)] for p in pitches] if frets is not None else None,
                next((n.source.stroke for n in group if n.source.stroke), None),
            )
        )
    return events


# ---------- key and spelling ----------


def _key(choice: str, notes: list[ScoreNote]) -> key.Key:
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
        for string, fret, harmonic, legato in event.frets or ():  # in pitch order, as the chord's notes
            mark = f"{TAB_MARK}{string}:{fret}" + (f":{harmonic}" if harmonic else "")
            if legato and kind in (None, "start"):  # on its first piece only
                mark += f":{LEGATO_MARK}{legato}"
            element.articulations.append(articulations.Fingering(mark))
        if event.stroke and len(event.pitches) > 1 and kind in (None, "start"):  # alphaTab: a pick stroke mark
            element.articulations.append(articulations.DownBow() if event.stroke == "down" else articulations.UpBow())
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
