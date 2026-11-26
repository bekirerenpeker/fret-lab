# Notes — implementation plan

Turning a track's audio into notes, tuned per region, shown in a piano roll and playable as a synth.
Status: **planned, not built yet.** Work through the phases at the bottom in order, one at a time.

---

## 1. The idea: two layers

1. **Raw computation** (expensive, run on demand): the transcription model (**Basic Pitch**) runs on the
   track's WAV and its raw output is saved. Track menu → **"Calculate notes"**. Can be run again any time
   (overwrites).
2. **Note creation** (cheap, numpy): per-region settings turn the raw output into notes.
   Fast enough to feel close to real time when a setting changes.

## 2. Files

```
tracks/<id>/
  regions.json                  each region gets "settings": {"notes": {...}}  (missing = defaults)
  notes/
    raw.npz                     Basic Pitch output: note / onset / contour grids (~86 frames/s) + frame times
    regions/<region_guid>.json  that region's notes, computed over its full span, + what they were made from
    notes.json                  merged final notes: what the piano roll, the synth and later steps read
```

- **Region settings live in `regions.json`** (creating / deleting a region carries its settings along).
  Nested under `"notes"` so later systems (rhythm, fretting) can add their own section.
- `Region` gets `settings: dict[str, dict] = {}`; old files without it keep working (serializer defaults).
- **Defaults**: the settings dataclass *is* the default (same pattern as the processing steps:
  `field(default=..., metadata=ui(...))`), so the existing `settings_form` builds the UI.
- `notes/` is created by "Calculate notes" (filled in place if it exists).

### Note format
```json
{"start_sec": 1.234, "end_sec": 1.567, "pitch": 52, "velocity": 0.71, "region": "<region guid>"}
```
`pitch` = MIDI number. `region` only in the merged file (which region the note came from).
Pitch bends: not kept for now.

## 3. Note settings (first version: Basic Pitch's own)

| Setting | Default | |
|---|---|---|
| Onset threshold | 0.5 | how sure the model must be a note *starts* |
| Frame threshold | 0.3 | how sure it must be a note is *still sounding* |
| Minimum note length (ms) | ~58 (lower than BP's 128, which deletes fast runs) | |
| Min / max frequency (Hz) | ~80 / ~1350 (guitar range) | |
| Melodia trick | on | recovers legato / hammer-ons, adds some false notes |

Extra filters (overtone removal, polyphony cap of 6, loudness floor, merging fragments) are **later**,
as a separate step, not in this plan.

## 4. Per-region calculation, caching, merge

- Each region's notes are computed from `raw.npz` over the region's **full span** and saved to
  `notes/regions/<guid>.json` together with a **key**: its notes settings + start / end + the raw file's
  identity (mtime / hash).
- A region is recalculated only if its key changed (settings edited, region moved / resized in the audio
  tab, or notes recalculated). Then only the merge runs again.
- Opening the Notes tab recalculates stale regions automatically. Files of deleted regions are removed.
- **Merge** (in core, topmost region wins):
  - each note belongs to the region that wins at its **onset** (`flatten_regions`); it keeps its full length,
    even past the border;
  - same-pitch notes that overlap are trimmed;
  - near-duplicates at borders (same pitch, onsets ~30 ms apart) are merged into one.
- **Real time**: sliders apply on release (as on the processing page), text input debounced ~300 ms;
  the calculation runs in the background and only the latest one counts (older results are dropped).
  Measured on Asturias in phase 2 to confirm it's fast enough (melodia trick is the slow part).

## 5. The Notes tab (UI)

Top to bottom, main area on the left, sidebar on the right:

- **Piano roll** (the main part, most of the height): keys on the left, notes as bars, the region colors
  as a background tint (same "topmost wins" segments as the waveform), center playhead.
  Pans / zooms with the same shared view as the waveforms (`viewchange` in the browser, no Python round trip).
  Pitch range auto-fits the notes found (+ a small margin). All notes in one strong color.
- **Channel lanes**: thin (~40 px), with their mute buttons.
- **Player row**: **synth / audio toggle**, play / pause, time, slider, duration.
- **Right sidebar** (collapsible, like the regions sidebar): one expandable item per region in priority
  order; header = color box + name, body = that region's note settings (built from the settings dataclass).
- Before "Calculate notes" was run: a message saying to use "Calculate notes" in the track menu.

## 6. Synth playback

- A toggle icon **left of play / pause** switches between the **audio track** and the **synth**.
  Tooltip shows the current one: "Playing: audio track" / "Playing: synth (notes)".
- The player stays as it is: play / pause / seek / Space work on one audio buffer. In synth mode the
  browser renders the merged notes into a second buffer of the same length (`OfflineAudioContext`) and
  plays that instead.
- Sound: one default guitar-like pluck (quick attack, decaying tone with a few overtones). A sound
  dropdown could come later (it's just a few parameters).
- When the notes change, the synth buffer re-renders in the background; the old one plays until it's ready.
- The channel mute buttons affect the audio track only.

## 7. Background job for "Calculate notes"

`gui/jobs.py` is generalized from "processing" to any job kind (`"processing"` / `"notes"`), keeping the
same rules: one job at a time, the source track can't be deleted meanwhile, home page badge
("Calculating notes…" / "Processing n/N"), cancel with confirmation, nothing written on failure / cancel.

## 8. Files (code)

```
core/notes/
  settings.py        NoteSettings dataclass (= the defaults, with ui() metadata)
  raw.py             run Basic Pitch -> raw grids; save / load raw.npz
  create.py          raw grids + NoteSettings + time span -> notes (numpy)
  merge.py           per-region notes + regions -> merged notes
core/models/note.py  Note dataclass
core/actions/notes.py  calculate_raw, region notes (with caching / stale check), merge, load notes
core/models/region.py  + settings field
gui/jobs.py            generalized job kinds
gui/pages/track/components/notes_tab/
  notes_tab.py         layout
  piano_roll.py/.js    the piano roll canvas (follows the shared view)
  notes_sidebar.py     region list with expandable settings
  (audio_view.js       + synth toggle and synth buffer rendering)
```

## 9. Phases

1. **Raw computation**: install Basic Pitch (check it works on Python 3.12, likely via its ONNX runtime),
   `core/notes/raw.py`, `notes/raw.npz`, `calculate_raw` action. Tested from a script on Asturias (speed,
   output shape).
2. **Note creation + regions + merge (core only)**: `NoteSettings`, `create.py`, `Region.settings`,
   per-region files with the stale key, `merge.py`, `notes.json`. Tested from a script, including timing
   of a full-song recalculation (to confirm "close to real time").
3. **Calculate notes in the app**: generalize `gui/jobs.py`, "Calculate notes" in the track menu,
   home page badge, cancel.
4. **Notes tab layout + piano roll**: thin lanes, player row, piano roll synced to the shared view,
   region tint, auto-fit pitch range, "not calculated yet" message, stale regions recalculated on open.
5. **Region settings sidebar**: expandable region items with the settings form, apply on release /
   debounced, background recalculation (latest wins), piano roll updates.
6. **Synth**: toggle + tooltip, offline rendering of the merged notes, buffer swap, re-render on change.
