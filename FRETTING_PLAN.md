# Fretting — implementation plan

Giving every note of the score a string and a fret (the step before a real tab view): a search over the
whole piece that keeps the hand in few, easy positions. Shown in a new Fretting tab as a "tab roll" with
the waveform, bar lines, metronome and a synth. Also: an "out of date" notice for Fretting and Sheet Music.
Status: **built (all 5 phases).**

Not in this step: the notated tab view / its PDF / its player (later, like the sheet music), hammer-ons,
slides, bends, vibrato, stroke direction, a chord-shape library, campanella, harmonics.

---

## 1. Principles

- **Same notes as the score**: fretting takes the score's notes (`notation.py`, built with the settings
  the sheet music was last generated with, defaults if it never was), so the tab and the sheet music can't
  disagree. How long a note really **rings** comes from its quantized note (`quantized.json`), not the
  score's (cut) length; times in seconds come from the rhythm.
- **One search over the whole piece**: the cheapest path through every step's options (forward pass, then
  back from the end); nothing is decided note by note.
- **Calculated on request**: "Calculate fretting…" in the track menu; not live. When its inputs changed
  since, the tab says so (section 8).
- **Any number of strings** (4-7): the algorithm only sees a list of string tunings.

## 2. Files

```
tracks/<id>/
  quantized.json      (exists) input: notes, their real lengths, regions
  rhythm.json         (exists) input: seconds (how much time the hand has to move)
  sheet_music.json    (exists) input: the score settings (voices, bass split, free-time rounding)
  fretting.json       (new) the result + what it was calculated with (section 6)
  regions.json        (exists) + per-region fretting preferences, Region.settings["fretting"]
```

## 3. Setup (the "Calculate fretting…" dialog; one per track)

- **Strings**: 4 / 5 / 6 (default) / 7. Changes the preset list and the number of string fields.
- **Tuning preset** for that string count (low -> high, MIDI):
  - 6: Standard E2 A2 D3 G3 B3 E4 (default) / Drop D / Half step down (Eb) / D standard / DADGAD / Open D /
    Open G / Drop C
  - 7: Standard B1 E2 A2 D3 G3 B3 E4 / Drop A
  - 4 (bass): Standard E1 A1 D2 G2 / Drop D
  - 5 (bass): Standard B0 E1 A1 D2 G2
  - Custom
- **String fields** (low -> high): the tuning as note + octave ("E2"); a preset fills them; editing one
  switches the preset to Custom; invalid entries are marked and block Calculate.
- **Capo**: 0-12. **Max fret**: default 19 (guitar), 20 (bass). Frets usable above the capo = max fret - capo.
- The dialog opens with the last-used setup. Saved in `fretting.json` (not per region: one instrument).

## 4. Preferences (per region, sidebar of the Fretting tab)

`FrettingPreferences` dataclass with `ui(...)` + help, `settings_form` (with Reset). First version (the
exact list and ranges are settled while tuning the weights in phase 1):
- **Avoid moving the hand** (0-100): how expensive position changes are.
- **Prefer open strings / low positions** (0-100).
- **Max stretch** (frets, at the 5th fret; wider higher up, narrower lower down).
- **Let notes ring** (0-100): how much cutting a still-ringing note costs.

A step uses the preferences of its notes' region (like quantize). Changing them doesn't recalculate:
the out-of-date notice appears (section 8).

## 5. The algorithm (core) — replaced by the finger-based engine, see FRETTING_V2_PLAN.md

1. **Notes**: `notation.py` gets a public `score_notes(quantized, settings, free_regions)`: the notes it
   writes (free-time rounded, merged), each with its voice (bass / melody; piano staff: lower / upper;
   one voice: melody) and its source quantized note. The score build uses it too (no second copy).
2. **Steps**: every spot where at least one note starts. Per step: its notes, its time in seconds
   (`BeatGrid.to_sec`), and the notes still ringing there (real end = the source quantized note's end).
3. **Out of range**: a note below the lowest open string (with capo) or above max fret can only be left out.
4. **Options per step** (pass 1, vectorized): every way to put the step's notes on different strings
   (fret 0 = open / capo), combined with each hand position that reaches all fretted notes: position =
   index-finger fret, reach = max stretch converted per position from real fret spacing (frets shrink
   ~5.6 % each). All-open options fit any position. Plus "leave out" options (a note dropped, fixed cost).
   Fingers: with the hand at the lowest fretted fret the index finger takes every note there (barre);
   with the hand lower the index is idle and only 3 fingers play. Notes on adjacent strings on one fret
   share a finger (partial barre, A shape). Stretch = how much wider than one finger per fret (so frets
   1-4 in first position are no stretch). Holding cost per option: stretch, barres, fingers pressing (a
   barre = one; open strings are cheaper), height on the neck, bass notes on high strings (guitars only),
   strings in the other order than the pitches, left-out notes.
5. **Moving cost** between options of consecutive steps: position change divided by the time between
   them (cheap across rests, expensive in fast runs; staying = free, so arpeggios over a held shape cost
   ~nothing), putting a note on a string that is still ringing (looked up along the previous option's own
   best path, so a bass note placed many steps earlier is protected), same pitch on another string than
   last time or than a note still ringing.
   **Shapes**: each path also carries the shape the hand holds: a fret per string and the barre. The
   barre is the index finger at the hand's fret from the highest string down to some string (2+ notes on
   that fret, nothing played open in its range); every string under it is held at its fret unless a
   finger is higher. Other fingers can lie across adjacent strings on one fret. Notes that fit the shape (a
   fret it holds, an open string neither held nor under the barre, the hand where it is) keep it as it
   is: free (also their fretted-note cost). Anything else makes a new shape: the new notes + the held
   fingers that stay inside the hand, in one of two ways the search chooses between: keep every finger
   that still fits (the barre stays down while the hand stays and nothing is played open under it), or
   keep only the ones still ringing. Costs: each finger put down, an open string under the old barre
   (lifts it), ringing notes let go (cut), and a little per step for each finger kept down that isn't
   ringing or played (so a shape stays only when its fingers get used again, and leftovers come up).
   Open strings while a shape stays down pay the height of the hand too. Computed once per distinct shape
   (many kept paths share one). Pass 3 writes each step's shape for the fretboard: a stretch where the
   shape only grows (same place, nothing let go, no string played open in it gets pressed) is one shape,
   shown whole from its first step.
6. **Search** (pass 2, forward): per step, for every option, the cheapest total from any option of the
   step before (numpy: all previous x all current at once) + where it came from; only the best ~200
   options per step are kept (dense chords stay fast). **Pass 3, backward**: from the cheapest last option
   follow the links back -> the string / fret of every note and the hand position of every step.
7. **Problems per bar**: left-out notes (and why: out of range / didn't fit), big stretches, hard jumps
   (big moves with little time); for the tint and the info line.
8. **Speed target**: a few seconds for Asturias / Entre dos aguas.

Weights live in one place (constants + the preferences); phase 1 tunes them on Asturias, Clair Obscur and
Entre dos aguas with a script that prints per bar: hand position, problems, left-out notes.

Later, only if needed: carrying "which strings ring" in the options (exact instead of the path lookup);
smarter discarding of obvious transcription mistakes; moving out-of-range notes an octave.

## 6. Result (`fretting.json`, `core/models/fretting.py`)

- **setup** (strings, tuning, capo, max fret), **notation settings used**, **preferences per region used**,
  **fingerprint** (section 8).
- **notes**: bar, beat, length (written), ring end (beats, real), pitch, velocity, region, voice, string
  (1 = highest, as in tab), fret (relative to the capo, as written in tab).
- **left out**: the same note fields + reason.
- **hand**: per step: bar, beat, position (index-finger fret), reach (highest fret it covers).
- **bars**: number, left out, stretches, jumps.

## 7. The UI

- **Track menu**: "Calculate fretting…" (disabled until quantized notes, reason written under it, like
  "Generate sheet music…"). Dialog: the setup (section 3), Cancel / Calculate, runs in the background with
  a spinner; afterwards "Fretting calculated" and the tab reloads if it was opened.
- **Fretting tab** (after Sheet Music), built on first open; messages when there are no quantized notes /
  no fretting yet. Otherwise, like the Quantized tab:
  - **AudioView** (synth + metronome) with **BeatLines** (beat / bar lines, metronome) around:
    - the **tab roll** (new `tab_roll.py/.js`, follows the view like the piano roll): one lane per string,
      highest on top, its tuning on the left (where the piano roll has its keys); each note = its fret
      number at its start on its string + a faint bar for how long it rings; zoomed far out the numbers
      become small marks; a thin **hand-position lane** below the strings ("5-8"); **left-out notes** as
      red marks in a strip above the strings; **hover** a note: pitch, string, fret (and the sounding note
      with a capo), bass / melody;
    - the waveform lanes below (as in the Quantized tab);
  - **problem tint**: bars with left-out notes / big stretches / hard jumps tinted like the Quantized
    tab's bar fit; the info line says what ("1 note left out, 1 big stretch here");
  - **synth plays the tab like a guitar**: a note rings until its string is played again (or its real
    end), so cut notes are heard;
  - **sidebar**: per-region preferences (section 4) + the setup used (read only: tuning, capo, max fret).

## 8. Out-of-date notice (Fretting and Sheet Music)

- `core/fingerprint.py`: one helper, a hash of the input files' bytes + the settings (as JSON).
- **Sheet music**: `sheet_music.json` stores the fingerprint of `quantized.json`, `rhythm.json` (tempo) and
  its settings. **Fretting**: `fretting.json` stores the fingerprint of `quantized.json`, `rhythm.json`, the
  setup, the notation settings used and every region's fretting preferences.
- Opening the tab (or changing a preference) compares it with the inputs now; if different, a small notice
  above the view: "The quantized notes or settings changed since this was made" + **Generate again** /
  **Calculate again** (runs with the last-used settings / setup, no dialog).
- Limit: `quantized.json` is updated when the Quantized tab is opened, so changes to the notes / rhythm show
  up after that.

## 9. Files (code)

```
core/constants.py                + TRACK_FRETTING_FILENAME
core/fingerprint.py              the shared fingerprint helper
core/fretting/
  tunings.py                     presets per string count, note name <-> MIDI
  settings.py                    FrettingSetup (dialog), FrettingPreferences (per region, ui() + help)
  fretting.py                    the algorithm (section 5)
core/models/fretting.py          FrettedNote, LeftOutNote, HandPosition, FretBar, Fretting
core/sheet_music/notation.py     + score_notes() (voice + source note), used by the score build too
core/actions/fretting.py         calculate_fretting, load_fretting, fretting_out_of_date, flat lists for
                                 the roll / synth / tint, set the region preferences
core/actions/sheet_music.py      + fingerprint saved, sheet_music_out_of_date
gui/pages/track/components/
  fretting_dialog.py             "Calculate fretting…"
  track_header.py                + the menu item
  fretting_tab/
    fretting_tab.py              messages / view / out-of-date notice
    fretting_sidebar.py          per-region preferences + setup used
    tab_roll.py, tab_roll.js     the tab roll
  rhythm_tab/beat_lines.*        + the fretting problem tint / info text
  audio_tab/audio_view.js        + synth notes that ring until their string is played again (if needed)
  sheet_music_tab/               + the out-of-date notice
gui/pages/track/page.py          + the Fretting tab, reloads after calculating
```

## 10. Phases

1. **Core**: tunings, setup / preferences, `score_notes`, the algorithm, `fretting.json`. A script runs it
   on Asturias, Clair Obscur and Entre dos aguas (standard tuning, and a capo / drop D case) and prints per
   bar: hand positions, problems, left-out notes; weights tuned until it looks playable. Speed checked.
2. **Out-of-date notice**: the fingerprint helper; Sheet Music gets its notice and "Generate again".
3. **Calculate dialog**: the menu item, the setup dialog (strings, presets, string fields, capo, max fret),
   calculating in the background, the setup saved / reopened.
4. **Fretting tab**: the tab roll (strings, fret numbers, ringing bars, hand lane, left-out marks, hover),
   waveform, beat / bar lines, metronome, the synth ringing like a guitar, the problem tint + info line.
5. **Sidebar**: per-region preferences, the setup used, the out-of-date notice + "Calculate again".
