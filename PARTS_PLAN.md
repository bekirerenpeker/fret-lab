# Parts (rhythm / lead and others) — implementation plan

Splitting a track's quantized notes into **parts** (for now: rhythm + lead), each fretted, written and
tabbed on its own, like separate guitars. Optional: a track that isn't split has one part with all its
notes and works as now.
Status: **all 4 phases built**. Also stroke directions (up / down) of strums, as the last phase.

Not in this step: splitting by instrument (the models' instrument labels aren't clean enough yet), playing
or showing several parts together (two staves, synth of all parts), one arrangement for one player.

---

## 1. Principles

- **The splitter is a black box**: quantized notes in, named parts out. Nothing after it knows or cares
  which splitter made the parts or what they are called; new splitters can be added later without
  touching the other steps.
- **The split is part of the Quantize step**: it is a setting of the track's quantizing, so it runs every
  time the notes are quantized again (the Quantized tab quantizes on every open / settings change). The
  parts can never be stale.
- **One part by default**: without a split, the track has one part "All notes" (id `all`), and every step
  behaves exactly as now.
- **Parts can be switched off** in the Quantized tab. The switches are kept per part id, so they survive
  quantizing again. Later steps skip switched-off parts (not calculated, not in the part pickers).
- **Calculate = all enabled parts**: "Generate sheet music…", "Calculate fretting…", "Generate tab…"
  calculate every enabled part with the same dialog settings. The tabs show one part at a time, picked
  with a **Part** dropdown.
- **Each part has its own result and fingerprint**: changing / switching one part doesn't mark the others
  out of date.

## 2. Data

### quantized.json

The bars stay shared (every part has the same bar numbers and lengths, so the parts line up); the notes
move into parts:

```python
@dataclass
class QuantizedPart:
    id: str  # stable, from the splitter: "all", "rhythm", "lead", ... (used in file names)
    name: str  # shown: "All notes", "Rhythm", "Lead"
    enabled: bool = True  # copied in from the switches (quantize_parts.json)
    notes: list[QuantizedNote] = field(default_factory=list)  # sorted by bar, beat, pitch


@dataclass
class Quantized:
    bars: list[QuantizedBar]  # as now: every bar from the first to the last note (of all parts)
    parts: list[QuantizedPart]  # in the splitter's order; at least one
```

- `Quantized.notes` goes away. A helper `part_view(quantized, part_id) -> Quantized-like` gives the bars
  + that one part's notes, so `score_notes`, `build_score`, `calculate_fretting` and the tab keep working
  on "a Quantized" without knowing about parts (they get `QuantizedPart` handed in; internally a small
  `PartNotes(bars, notes)` object with the same two fields they use now).
- Old quantized.json files (with `notes`) are simply quantized again when the Quantized tab opens (it
  rewrites the file every time); `load_quantized` reads an old one as one part `all`.
- Bar stats (error, free, merged) stay per bar over all notes, as they are made before the split.

### quantize_parts.json (new, per track)

The track's split setting and switches (only the track has a split, not each region):

```json
{"splitter": "none", "settings": {}, "off": ["lead"]}
```

- `splitter`: `"none"` (one part) or a splitter's key (`"rhythm_lead"`).
- `settings`: that splitter's settings (its own dataclass, shown with `settings_form` like everything else).
- `off`: part ids switched off (kept even when the parts change: a part that comes back is still off).

### Per-part results

Each part's results go in `tracks/<id>/parts/<part id>/`:
`sheet_music.musicxml`, `sheet_music.json`, `fretting.json`, `tab.musicxml`, `tab.json` (the same files as
now, one folder per part).

- Old results at the track's root are moved into `parts/all/` the first time they are looked for (a small
  one-off move in the actions; their fingerprints then say "out of date", since the inputs are now hashed
  per part, see below).
- Results of parts that no longer exist (split changed) are deleted when the next calculation runs.
- `sheet_music_file`, `fretting_file`, `tab_file`, `load_fretting`, `has_*`, `*_out_of_date`,
  `load_*_settings` all take a `part_id`.

### Fingerprints

Now they hash the whole quantized.json file. Per part they hash **the part's notes + the bars** (as data,
not the file), so a change in the other part, or switching a part on / off, doesn't touch them. The rest
of each fingerprint (rhythm, settings, regions, preferences) stays as now.

### Settings

The dialog settings (sheet music settings, fretting setup, tab settings) are **one set for all parts**, as
chosen in the dialog, saved in each part's result (so "Generate again" / "Calculate again" in a tab redoes
only that part with its own saved settings). Decided: one fretting setup for all parts (section 8).

## 3. Splitters (core/quantize/parts/)

```python
@dataclass
class Splitter:
    key: str  # saved in quantize_parts.json
    name: str  # shown in the picker
    settings: type  # its settings dataclass (ui() metadata, like the other settings)
    split: Callable[[list[QuantizedNote], list[QuantizedBar], Rhythm, object], list[QuantizedPart]]

SPLITTERS = {"none": ..., "rhythm_lead": ...}
```

- `none`: one part `all` / "All notes" with every note.
- `rhythm_lead`: section 6. Parts `rhythm` / "Rhythm" and `lead` / "Lead".
- The rest of the system only reads `SPLITTERS[key].split(...)`; a part may be empty (still listed, with
  0 notes).
- `update_quantized` quantizes as now, then runs the track's splitter, copies the switches into
  `enabled`, and saves.

## 4. The Quantized tab

- **Parts card** at the top of the sidebar, above the per-region quantize settings:
  - **Split**: None / Rhythm + lead. Changing it quantizes again (as a region setting change does).
  - The splitter's settings under it (none for None).
  - One row per part: colour, name, note count, a switch. Hidden while there's only one part.
  - **Stroke directions** on / off (phase 4, section 7).
- **Every change in the Parts card updates right away**: changing the splitter, any of its settings or a
  part's switch saves `quantize_parts.json` and runs the same background re-quantize as a region setting
  change (`_recalculate`: quantize, split, save, redraw the roll, synth and part rows). Nothing in the
  notes or the rhythm has to change to see it. The Sheet Music, Fretting and Tab tabs read the parts again
  every time they are opened, so their Part dropdowns and out-of-date notices follow too.
- **Piano roll**: notes coloured by part (the same colour mechanism as instruments in the Notes tab,
  `set_instruments` with the parts as "instruments", hover shows the part name). Switched-off parts aren't
  drawn and aren't played by the synth.
- Bar fit tint: unchanged (over all notes).

## 5. Sheet Music, Fretting, Tab

- **Part dropdown** at the top of each of the three tabs: the enabled parts. Hidden while there's only one.
  One choice per track, shared by the three tabs (pick Lead in Fretting, the Tab tab shows Lead too); kept
  in memory while the app runs, first part by default.
- **Dialogs** ("Generate sheet music…", "Calculate fretting…", "Generate tab…"): one Calculate runs every
  enabled part, one after the other, in the same background run. The dialog says which parts it does
  ("For: Rhythm, Lead"). If one part fails (e.g. no notes), the others are still saved and the error names
  the part.
- **Messages per part**: a part switched on later that has no result yet shows "No fretting for Lead yet:
  use Calculate fretting…" (like the "no result" messages now). The out-of-date notice is about the shown
  part; "Calculate again" redoes only that part.
- **Fretting tab**: sidebar, tab roll, fretboard and synth show the picked part (the "Calculated for" card
  is that part's setup and counts).
- **Score views**: the routes get the part: `/track-sheet-music/{track_id}/{part_id}`,
  `/track-tab/{track_id}/{part_id}`.
- **Track menu**: "Generate tab…" is enabled when any enabled part has a fretting.
- PDF export, titles: unchanged (the title is the track's / the settings' title for every part).

## 6. The split algorithm (rhythm / lead)

For strummed songs (rhythm chords + a lead line). Fingerstyle pieces split into nonsense (tried on Clair
and Howl: about half / half), so the split stays off by default.

1. **Strums**: a spot (bar + beat) where at least *minimum notes in a strum* (setting, default 3) notes start.
2. **Chord stretches**: consecutive strums that share most of their pitches (at least 60 % of the smaller
   set, at most 4 beats apart) belong to one stretch. The stretch's **chord** = the pitches in at least
   half of its strums. Many strums back each chord, so one wrong or missing note doesn't break it.
3. **Labels**:
   - **Rhythm**: the chord's pitches in each strum, and notes below the chord (in a strum or alone: the
     guitarist's own bass notes; a bass instrument is removed by the processing beforehand).
   - **Lead**: everything else: pitches in a strum that aren't the chord's, notes between strums, and a
     chord pitch held at least twice as long as the rest of its strum.
4. **Partial strums** (the strum pattern): a chord-pitch note on a spot with fewer notes than a strum is
   part of a strum the model only half heard if the bars around it (2 before, 2 after) strum on the
   same beat in at least half of them: rhythm. Otherwise lead. Comparing only with nearby bars lets the
   pattern change between sections and stop for a bar or two.

Tried as a script: Entre Dos Aguas 8970 rhythm / 1263 lead, Sultans of Swing 879 / 347; the bars checked
by hand read as expected.

Known losses (accepted):
- a lead note on the same pitch as a chord note in the same strum stays rhythm (the lead loses it);
- a lead note that is a chord pitch, on a spot where the pattern strums, counts as a partial strum;
- a lead run going below the chord's bottom note is counted as bass (rhythm).

Settings: **minimum notes in a strum** (default 3). Everything else is fixed.

Later, maybe: melody continuity (a chord pitch in a strum that continues the lead line stepwise goes to
the lead) to win back some hidden lead notes.

## 7. Stroke directions (up / down)

A separate step after the split, with no part in it: every strum gets a direction. It works on strums
(spots where at least 3 notes start together; its own fixed number, as it may run without the
splitter) in **any part**, so it works without a split
too (on part "All notes"); a lead part rarely has any strums, so it rarely gets any.

Checked beforehand: the notes themselves can't tell. MuScriptor gives every note of a strum the same start
time (all 1707 strums of Entre Dos Aguas), no loudness, and its timing against the beat is the same on every
sixteenth. The audio has it: a strum takes ~10-40 ms to cross the strings.

### How

1. **Measure each strum in the audio** (the same audio the notes were calculated from, so the processed
   one): for each of the strum's pitches, when its note starts, in a narrow band around that pitch (its
   fundamental and first harmonics), to the millisecond. Then: do the low strings start first (down) or
   the high strings (up)? This gives a score per strum from -1 (clearly up) to +1 (clearly down); near 0
   = can't tell (all at once, too few notes, too much noise).
2. **Blur over the pattern**: each strum's score is mixed with the scores of the strums on the same beat in
   the bars around it (2 before, 2 after), each weighted by how alike that bar's strum pattern is to this
   one's (which beats are strummed). Same pattern: they back each other up, so one noisy strum can't flip
   it. A bar where the strumming changes or stops has a different pattern, so it gets little weight and
   the bars around it don't overwrite it. The strum's own score always counts most.
3. **Unsure strums** (blurred score still near 0) get the **pendulum rule**: down on the main pulse of the
   stretch's strumming subdivision, up in between.

Each strum then has a direction and where it came from (audio / pendulum).

### When it runs and where it is kept

- **Part of the quantize pipeline**, as its last stage: quantize -> split -> strokes, switched on / off
  with **Stroke directions** in the Parts card (off by default). So it updates like everything else in
  the Quantized tab (section 4), with no separate menu action and no extra out-of-date logic.
- **Kept on the notes**: `QuantizedNote.stroke: str | None = None` ("down" / "up"; None = no strum or
  switched off), every note of a strum the same. No exception anywhere: the per-part fingerprints hash the
  notes, so changed strokes mark sheet music / fretting / tab out of date like any note change, and the
  later steps just carry the field along (`ScoreNote` -> `FrettedNote`).
- **The audio measuring is the slow part** (a few seconds on a long song), and the Quantized tab
  re-quantizes on every open. So step 1's scores are cached per track (`quantize_strokes.npz`: strum time +
  pitches -> score) and only strums that aren't in it are measured; the blur and the pendulum rule are
  cheap and run every time. (Built as `quantize_strokes.json`: strum time + pitches -> measured slope, thrown
  away when the audio file changes.)

### Where it is shown

- **Quantized tab**: a small arrow (down / up) above each strum in the piano roll; a fainter arrow when it
  came from the pendulum rule.
- **Fretting tab**: the same arrows on the tab roll.
- **Tab (and sheet music)**: written into the MusicXML as stroke marks on the strum's chord, which alphaTab
  draws above the tab (which MusicXML mark alphaTab shows best is checked when building it).

## 8. Decisions

1. **Fretting setup: one for all parts** (one dialog, as above). A per-part override (e.g. a different
   transpose for the lead) can be added later without changing anything else in this plan.

## 9. Phases

1. **(built) Parts in the data + Quantized tab**: `QuantizedPart`, `quantize_parts.json`, the splitter registry with
   only `none`, the Parts card (picker with only None, switches), colouring by part, `part_view`. The
   later steps use part `all` so everything works as before.
2. **(built) Per-part results**: the `parts/<id>/` files and move of old results, per-part fingerprints, all
   enabled parts calculated in the three dialogs, Part dropdown in the three tabs, the score routes, the
   menu check.
3. **(built) Rhythm / lead splitter**: section 6 (`core/quantize/parts/rhythm_lead.py`).
4. **(built) Stroke directions**: section 7 (`core/quantize/strokes.py`), with the choice Off / Pendulum /
   From audio. Audio test on Entre Dos Aguas (guitar only): a window of 30 ms before / 70 ms after the strum
   gives realistic spreads (~33 ms); wider windows reach into the next strum and give nonsense. Almost every
   strum measures "low first", so the slopes are centred on the track's median (a filter bias). Whether the
   audio really tells directions is still open: judged by ear in the app.
