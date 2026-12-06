# Fretting v2: thinking in fingers — implementation plan

A new fretting engine whose state is the hand itself: where each finger is. It replaces the search in
`core/fretting/fretting.py` (hand position + held frets), which can't tell "same shape, a few frets up" from
"same place, every finger changes", and has nothing to hang legato or slides on.
Status: **built** (all 3 phases).

Stays as it is: the inputs (the part's score notes, transpose / fit into range, harmonics marks, fretted
harmonics), the setup dialog, the Fretting tab, the tab export, the fingerprints. Old frettings show as out of
date once (the saved format grows).

Not now: tuning the costs against reference passages, a "why" (cost breakdown) on hover, thumb-over bass
notes. Tuning comes later; this step only has to make the right things *possible* and cheap.

---

## 1. Principles

- **The state is the fingers.** Each of the 4 fretting fingers is on (string, fret) or lifted, plus whether
  the index finger is barring (from which string). The hand position follows from the fingers.
- **The tab is what matters, the fingering is the means.** The tab shows strings and frets; the search
  judges each string / fret choice by the cheapest way to finger it. An odd imagined fingering only matters
  if it makes the search pick a worse fret.
- **Whole piece, not step by step.** Same kind of search as now: per step every option, the cheapest path
  to it from the step before, keep the best few, trace back from the end. Nothing greedy.
- **Flat inside the comfortable zone.** A cost is 0 while something is comfortable and only rises past
  it, so near-equal ways (hold the shape / move a little) stay near-equal instead of chasing tiny gains.
- **Few, clear costs** rather than many fine-grained ones.

## 2. What a step's options are

A step = the notes starting together (as now).

1. **Strings**: every way to put its notes on different strings (as now; left-out notes cost
   `W_LEAVE_OUT`; harmonic / fretted harmonic options as now).
2. **Fingers** for each such way: the fretted notes get fingers 1–4 so that a higher finger is never on a
   lower fret (same fret: across adjacent strings by one finger, or by neighbouring fingers). The index can
   barre: its fret on every string from the highest down to its lowest note there.
3. **Fingers not playing** can stay where they were (holding a note that still rings, or ready for later)
   or lift; that is decided by the transition (section 4), not enumerated here.

Each (strings, fingers) option gets its **holding cost** (section 3). Only the cheapest `MAX_OPTIONS` per
step go on.

## 3. Holding a shape (per step)

Comfortable, cost 0:
- **One finger per fret** from the index: finger k at index fret + (k − 1).
- Adjacent strings on one fret under one finger (the A-shape mini barre).
- Open strings that no finger has to dodge.

Costs (all in real fret widths: frets near the nut are wider, as now):
- **Stretch, per finger pair** (not per hand): past the pair's comfortable span. Index–middle may stretch
  the most, middle–ring and ring–pinky the least. The `max_stretch` preference sets the limits (hand size).
  Past the limit: not possible.
- **Finger order**: a higher finger on a lower fret: not possible. Crossed fingers: not possible.
- **Twist**: the pinky fretting a lower (bass side) string than the index, both fretted, strings apart.
- **Pinky** used: small. **Each finger pressing**: small (× `prefer_low`). **Barre**: small.
- **Barre + an open string under it**: not possible (the barre presses it).
- **Height** on the neck: per fret above the first (× `prefer_low`), as now.
- **Four fingers + a barre**: extra, small per step it's held.
- **A finger below its place** with the index at the first fret (the pinky alone on fret 1): per fret.
- **Squeezed fingers**: two fingers on frets closer than the fingers between them need (1 and 3 on one fret).
- Kept from now: a bass note on a high string, notes on strings in the other order than their pitches.

## 4. Changing shape (between steps)

The core of it. Per finger, by what it does:
- **Stays** on its spot: 0 (fingers kept down are free; a chord shape already held beats a "lighter" one).
- **Slides along its string** (the guide finger): small, per fret.
- **Moves to another spot**: lift + place + its distance (strings and frets).
- **Placed** from lifted: place cost. **Lifted**: 0.

So "the whole shape shifts up 2 frets" is cheap (every finger slides), "same place, every finger changes" is
expensive (every finger moves), and a shape held over several steps costs nothing.

On top:
- **Time**: the change cost grows when there is little time for it (fast changes, × `avoid_moving`).
- **Cutting ringing notes**: a ringing note's finger lifted / moved or its string played again (× `let_ring`),
  as now.
- **Lifting part of a barre** to free a string under it: possible, but costs its own `W_BARRE_LIFT` plus
  the barred notes it cuts, so it's not the go-to.
- **The same finger jumping to another string on the next note**: its move cost already covers it (lift +
  place + a cut if it rang).

## 5. Legato and slides

The fretting decides a passage is easiest played with them; nothing is detected in the audio. Only for
**two single notes in a row on the same string**, the second starting when the first ends (no rest between),
both melody (or both bass), within reach:
- **Hammer-on** (up): the finger on the first note stays, a higher finger lands on the second.
- **Pull-off** (down): the finger on the second note (or the open string) is already there, the first lifts.
- **Slide**: the same finger moves from the first fret to the second (up to ~5 frets).

Each is cheaper than picking the note (a bonus × the new preference **Use legato**, 0 = never, 100 =
whenever it fits; default 50). The two notes may be at most 0.25 s x Use legato / 50 apart (any at 100), so
at 50 it is for fast notes. Shifting a pattern across the neck needs no special case: the same fingers on
the same strings, shifted, are already cheap (section 4); where a single note moves that way, it's a slide.

`FrettedNote.legato`: `"h"` / `"p"` / `"s"` on the second note (None = picked).

## 6. The search

- State per kept path: the 4 fingers' (string, fret) or lifted, the barre, what still rings on each string.
- Per step: for every kept state × every option, the transition cost (section 4) + the option's holding
  cost (section 3) − legato bonus (section 5), vectorized (numpy) as now; the cheapest per new state.
- **Keeping enough variety**: the best `BEAM` overall **plus** the best few per (hand position, shape)
  group, so "hold the shape" and "move around" both stay alive until the music decides. Without this the
  kept states can all be near-copies of one idea and the alternatives are lost early.
- Trace back from the cheapest last state.
- Target: a 4-minute piece in ~10 s or less.

## 7. Output and showing it

- `fret_notes` keeps its interface (NoteIn in, NoteOut / StepOut out). StepOut gains the fingers
  (`[[finger, string, fret], ...]`); barre / partials / held for the fretboard come from them.
- NoteOut / FrettedNote gain `legato`.
- **Fretting tab**: `h`, `p`, `/`, `\` between the two notes on their string, as tabs write them; the
  hover says "hammer-on from 5" etc.
- **Tab export**: MusicXML `<hammer-on>` / `<pull-off>` (start on the first note, stop on the second) and
  `<slide>` in `<notations>`; alphaTab reads all three (check it draws and plays them).
- **Preferences**: the four as now (their meaning mapped onto the new costs) + **Use legato**.

## 8. Phases

1. **The engine** (built): finger states, options, holding + changing costs, the variety-keeping search, same
   interface; the fretboard drawn from the fingers. The old search is removed.
2. **Legato and slides** (built): the bonuses, `FrettedNote.legato`, the marks in the Fretting tab, the Use legato
   preference.
3. **Tab export** (built) of hammer-ons, pull-offs and slides.

## 9. Later (not in this plan)

- Reference passages (bars + the tab you'd play) and a score of how close the output gets, for tuning.
- "Why" on hover: a step's cost breakdown in the Fretting tab.
- Thumb-over bass notes, as an option.
