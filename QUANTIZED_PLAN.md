# Quantized — implementation plan

Combining the notes and the rhythm: every note gets a place in the music (bar, beat in the bar, length)
instead of a time in seconds. Shown in its own tab as a piano roll on the beat / bar grid, over the waveform,
playable with the synth and the metronome. Settings per region.
Status: **built (all 4 phases).**

Not sheet music: no staff, rests, ties or voices here. This is the musical-time data the later steps
(notation, tabs) are built on.

---

## 1. Principles

- **Only timing changes.** This step answers "where does each note sit in the music". It does not add,
  remove or repair notes: that is the notes stage's job. Bad notes in -> visibly bad notes out, so they
  get fixed where they come from. The only exception follows directly from snapping: two notes of the
  same pitch landing on the same spot become one.
- **Musical time is the data, seconds are only for display.** `quantized.json` holds bars, beats and
  lengths. Drawing and playing lay them out on the rhythm's beats (beat position -> seconds). A rhythm
  recalculated / copied later just moves the same notes onto the new beats.
- **Exact fractions** (`fractions.Fraction`: 1/4, 1/3, ...) for positions and lengths, never floats.
- **Honest about the fit.** How far notes had to move is measured per bar and shown; nothing is switched
  or fixed automatically because of it. Badly fitting passages are handled by the user (region settings,
  e.g. free time).

## 2. Files

```
tracks/<id>/
  notes/notes.json   (exists) the merged notes, in seconds: input
  rhythm.json        (exists) beats + downbeats: input
  regions.json       (exists) each region's "settings" gets a "quantize" entry next to "notes"
  quantized.json     (new) the result, compact JSON:
    {
      "bars":  [{"number": 1, "beats": 3, "error": 0.04, "free": false, "merged": 0}, ...],
      "notes": [{"bar": 12, "beat": "3/2", "length": "1/2", "pitch": 52, "velocity": 0.71, "region": "<guid>"}, ...]
    }
```

- `bar`: bar number (1 = the rhythm's first downbeat, as in the Rhythm tab; bars before it are 0, -1, ...).
- `beat`: where the note starts inside its bar, in beats from the bar's start ("0", "3/2" = 1.5 beats in).
- `length`: in beats ("1/2" = half a beat); may run past the bar line (ties are a notation matter, later).
- `bars[].error`: average distance (in beats) the bar's note starts were moved (merged notes included); `free`: in free time;
  `merged`: notes that snapped onto the same spot as another of the same pitch (a sign the grid is too coarse).
- No per-region cache (unlike notes): quantizing takes milliseconds, so it is recalculated in one pass
  whenever the tab is opened or a setting changes; the file is always the latest result. Each note uses
  the settings of the topmost region at its start (the same rule as the notes merge).
- No original times stored: they are in `notes.json`; the snapped seconds come from the rhythm.

## 3. Settings (per region, `Region.settings["quantize"]`)

`QuantizeSettings` dataclass with `ui(...)` metadata + help texts (so `settings_form` builds it, with
"Reset to defaults"); missing values = defaults.

- **Finest grid**: Whole beat / Half beat / Quarter beat (default Quarter beat = 16ths when the beat is a quarter);
- **Triplets** (off): also allow thirds (and sixths, with Quarter beat) of a beat;
- **Smart snapping** (on): each attack snapped on its own by a search over the piece (see 4.3); off: one
  grid per beat;
- **Snap tolerance** (10 % of a beat): smart: how strongly coarser points are preferred; off: how close all
  notes of a beat must be to a coarser grid for that coarser grid to be used (see 4.3);
- **Free time** (off): don't snap in this region; positions are kept on a very fine grid (1/48 beat).

## 4. The quantizing

1. **Beat grid**: the rhythm's beats, extended before the first / after the last beat with the nearest
   beat spacing, far enough to cover every note. Bars: the rhythm's downbeats, extended the same way in
   bars of the most common beats per bar (numbered 0, -1, ... before bar 1).
2. **Seconds -> beat position**: a note start between beat i and beat i+1 is at i + (fraction of the way),
   so tempo changes and rubato are followed automatically.
3. **Snap starts, per beat**: the notes starting in one beat are snapped together, to one subdivision:
   the coarsest allowed one (1, 1/2, 1/4, + 1/3, 1/6 with triplets; limited by Finest grid) that has all
   of them within the tolerance; if none does, the finest allowed one. (Snapping notes one by one would
   mix e.g. triplets and sixteenths inside a beat.) A start can round up onto the next beat.
   **Smart snapping** (`smart.py`, the default) instead: starts closer than ~half a finest-grid step are one
   attack (a chord, a strum, a bass played a bit early), and every attack gets its own point by one search
   over the piece (cheapest path). Costs: the distance moved, measured against the track's own looseness
   (the spread of the attacks played near a beat); how fine the point is (beat < half < third < quarter <
   sixth, scaled by the snap tolerance); the time to the attack before compared with how it was played;
   two attacks on one point; triplet and quarter points mixed in one beat. Bars that repeat (most attacks
   matched by timing and a shared pitch) are snapped from the average of all their plays. So a beat can
   hold plain half-beat notes and two sixteenths at once.
4. **Lengths**: the note end is turned into a beat position the same way and snapped to the finest allowed
   grid; length = snapped end - snapped start, at least one grid step; cut where the same pitch starts again.
   Smart: an end played next to a later attack stops there, else on the cheapest point (looser, and finer
   points cost more than for starts).
5. **Same pitch on the same spot**: merged into one note (the longer length, the stronger velocity).
6. **Free-time regions**: positions and lengths rounded to 1/48 beat instead (effectively unsnapped).
7. **Bars**: each note gets its bar + beat in the bar; each bar its beats per bar, error and free flag.

## 5. The Quantized tab (UI)

A fourth tab, **Quantized**, laid out like the Notes tab:
- piano roll of the quantized notes (laid out in seconds through the rhythm, so they sit over the audio),
  with the beat / bar lines + bar numbers over it (the Rhythm tab's `BeatLines`, wrapping the piano roll
  and the lanes) and the thin waveform lanes below;
- bars with a high error get a faint warm tint (display only);
- player row: synth toggle (plays the quantized notes), metronome toggle + volume, play / pause, time;
- info line (beats per bar, BPM here), as in the Rhythm tab;
- right: collapsible sidebar, one item per region (topmost first) with its quantize settings + Reset;
  changing one re-quantizes and redraws;
- before notes or rhythm exist: a message saying which is missing and where to calculate it.

Nothing in the Audio, Notes or Rhythm tabs changes (their components are reused, not modified, except
the optional bar tint added to `BeatLines`).

## 6. Files (code)

```
core/quantize/
  settings.py        QuantizeSettings (= the defaults, ui() metadata + help)
  grid.py            extended beat grid + bars, seconds <-> beat position
  quantize.py        notes + rhythm + per-note settings -> Quantized (sections 4.2-4.7)
core/models/quantized.py  QuantizedNote, QuantizedBar, Quantized
core/serialize.py         + Fraction <-> "n/d" text
core/actions/quantize.py  update_quantized (read inputs, quantize, save), load_quantized,
                          quantized_seconds (flat notes in seconds, for the roll + synth)
core/actions/region.py    + set_region_settings(..., key, settings) (notes' set_region_note_settings uses it)
gui/pages/track/components/
  quantized_tab/
    quantized_tab.py       layout + recalculation (like NotesTab)
    quantized_sidebar.py   per-region settings
  rhythm_tab/beat_lines.*  + optional bar tint
gui/pages/track/page.py    + the Quantized tab
```

## 7. Not in this plan (added when needed)

Sheet-music display (staff, rests, ties, beaming, voices, key), automatic free time or other automatic
fixes, changing notes (that belongs to the notes stage), the tab / fretting stage.

## 8. Phases

1. **Core quantizing**: `QuantizeSettings`, models, Fraction serialization, `grid.py`, `quantize.py`.
   Tested from a script on Asturias and Clair Obscur: subdivisions picked, error per bar (rhythmic vs slow
   parts), merged duplicates, beat position -> seconds round trip.
2. **Actions + file**: `quantized.json`, `update_quantized`, `load_quantized`, `quantized_seconds`,
   region settings under "quantize" (`set_region_settings`). Tested from a script.
3. **Quantized tab**: piano roll + beat / bar lines + lanes, bar error tint, synth + metronome, info line,
   missing-input messages.
4. **Region settings**: the sidebar with each region's quantize settings + Reset, re-quantizing on change.
