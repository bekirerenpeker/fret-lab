# More note models, instruments, models manager — implementation plan

More note models (single- and multi-instrument), every note labelled with an instrument (switch instruments
on / off in the Notes tab), clearer model pickers (what each is good for, how reliable, how fast), and a
**Models** manager to download / delete models (note models and separation models) instead of shipping
them all.
Status: **all 7 phases built.**

Not in this step: training own models, the online MVSep API, mapping instruments for later steps (fretting
per instrument, one staff per instrument), moving out-of-range notes.

---

## 1. Principles

- **One note format for every model**: every note has an `instrument` (the model's own name for it).
  Single-instrument models give a fixed one (GAPS: "Guitar", Kong / hFT: "Piano", torchcrepe: "Melody",
  Basic Pitch: "Notes"). Nothing after the Notes tab has to care which model made the notes.
- **Instruments are a Notes-tab matter**: switched-off instruments are left out of `notes.json`, so
  Quantized, Sheet Music, Fretting and Tab see them as if they were never there (their out-of-date notices
  already react to changed notes).
- **Two kinds of settings per model**, as now:
  - **generation settings** (the "Calculate notes…" dialog): how the model runs; changing them = running
    it again. Only models that have useful ones show any.
  - **region settings** (Notes sidebar): turning the saved raw output into notes, cheap, live. Each model
    only shows the settings it can support (no onset threshold for a model that has no onset output).
- **Nothing big is shipped**: models are downloaded from the **Models** manager and can be deleted again.
  Pickers show only installed models + "Get more models…". Basic Pitch (0.2 MB) and the beat models
  (rhythm) stay built in.
- **Deleting a model doesn't break a track**: a track's notes come from its saved raw output, so its
  region settings still work; only running that model again needs it installed.

## 2. The models

| Model | Kind | For | Raw output (what can be tweaked) | Generation settings | Package |
|---|---|---|---|---|---|
| **Basic Pitch** (built in) | probabilities | anything, rough | note / onset / contour per frame (as now) | — | (as now) |
| **GAPS** | probabilities | guitar (classical, solo) | as now | — | (as now) |
| **torchcrepe** | pitch + confidence | one line at a time: voice, solo lines | pitch (cents) + confidence + loudness per 10 ms | model (tiny / full), smooth pitch (Viterbi) on / off | `torchcrepe` |
| **Kong piano** | probabilities | piano | onset / offset / frame / velocity per key, 100 fps | — | `piano_transcription_inference` (only its model class; our own note picking) |
| **hFT-Transformer** | probabilities | piano, most accurate | onset / offset / frame / velocity per key | — | none: its network copied into `core/notes/hft_model.py` from Sony's repo (MIT), checkpoint from their release |
| **MR-MT3**, **MT3 (PyTorch)**, **YourMT3** | note list | full mixes, many instruments | the notes it wrote (start, end, pitch, velocity, instrument) | — | `mt3-infer` (one package for all three) |
| **MuScriptor** (small / medium / large) | note list | full mixes, many instruments, newest | the notes it wrote | size (of the installed ones), instruments to expect (any by default) | `muscriptor` (from its GitHub) |

- Each size of MuScriptor and each MT3 variant is its **own entry in the Models manager** (installed
  separately); in the picker MuScriptor is one entry with its sizes as a generation setting.
- **Licences** (fine for personal use, shown in the manager): MuScriptor weights CC BY-NC 4.0 and gated
  (free Hugging Face account + accepting its licence on its page, section 7); GAPS MIT; mt3-infer MIT;
  hFT code MIT, weights CC BY-NC-SA 4.0.
- Python packages go into the venv like the others (small); only the weights are downloaded by the
  manager. Checked per phase: that the package installs next to audio-separator (torch / transformers
  versions) on Python 3.12.

### Region settings per kind (sidebar)

- **Probabilities, piano** (Kong, hFT; shared code `core/notes/piano_rolls.py`): onset threshold, offset
  threshold, frame threshold, minimum note length, lowest / highest note.
- **Pitch + confidence** (torchcrepe, `core/notes/crepe.py`): confidence threshold, minimum note length,
  pitch change that starts a new note (cents), split on attacks (sensitivity: a loudness jump on the same
  pitch starts a new note, else repeated notes would join), smoothing, lowest / highest note.
- **Note list** (MT3 family, MuScriptor; shared `core/notes/note_list.py`): minimum note length, lowest /
  highest note, loudness floor (only if the model gives velocities; checked when building).
- Basic Pitch, GAPS: unchanged.
- The cleanup filters (sidebar, per track) stay available for every model.

## 3. Instruments

### Data

- `Note` gains `instrument: str = ""` (old files: "" = the model's fixed name). Saved in
  `notes/regions/<guid>.json` and `notes.json`.
- `notes.json` becomes `{"instruments": [...], "notes": [...]}` (a bare list = old file, still read):
  - **instruments**: every instrument found in the track (also switched-off ones), each with its family,
    note count, colour and on / off;
  - **notes**: only the notes of switched-on instruments (what every later step reads, unchanged).
- **Switches** per track in `notes_instruments.json`: `{"off": [...], "on": [...]}`, only what the user
  changed. Default: everything on, except the **Drums** family (off, but listed).
- **Merge / cleanup** with instruments: same-pitch duplicates (region borders, merge fragments) only merge
  within one instrument; switched-off instruments are removed **before** the cleanup filters (so their
  notes can't make others look like overtones).

### Families (`core/notes/instruments.py`)

- A table from every name a model can give to a family: General MIDI's 16 families for the MT3 models
  (Piano, Chromatic Percussion, Organ, Guitar, Bass, Strings, Ensemble, Brass, Reed, Pipe, Synth Lead,
  Synth Pad, Synth Effects, Ethnic, Percussive, Sound Effects) + **Drums** + the fixed names (Guitar,
  Piano, Melody -> Voice / Melody, Notes -> Other) + MuScriptor's names mapped by hand.
- Anything not in the table goes to **Other**, so no note is ever invisible.

### Colours

- Each instrument gets its own colour: a fixed palette (~16 distinct colours), picked by the instrument's
  name (stable hash), so an instrument has the same colour in every track. One instrument only: today's blue.
  (Later, if it gets too colourful: colour per family.)

### The sidebar (top of the Notes sidebar, when there are notes)

```
Instruments
 [x] ▾ Guitar            412
       [x] ■ Acoustic Guitar (nylon)   380
       [x] ■ Electric Guitar (clean)    32
 [~] ▸ Piano              96      (some of its instruments are off)
 [ ] ▸ Drums             210
```

- Only families found in the track; each folds open to its instruments (closed at first). A family's
  checkbox switches all of its instruments (half-checked when mixed); each instrument has its own.
- A switch recalculates the notes (cached per region, so only merge + cleanup run) and redraws the roll.
- The piano roll draws each note in its instrument's colour; hover shows its instrument too. The synth
  plays only the switched-on notes (it plays `notes.json`).

## 4. The model picker ("Calculate notes…")

```
( ) GAPS guitar model                                   Fast
    [guitar] ●●●  [piano] ○○○  [voice] ○○○
    Trained on classical guitar. …
(•) MuScriptor                                          Slow
    [many] ●●○  [guitar] ●●○  [piano] ●●○
    …
    Size: [medium ▾]   Instruments to expect: [any ▾]

Get more models…   (opens the Models manager)
```

- Only installed models; the generation settings of the chosen model below it (the `settings_form`, from
  the model's `generation` dataclass; the last-used values per track).
- **Good for**: an icon per kind of music (guitar, piano, voice, many instruments, anything) with 1-3
  dots. Icons: Material `piano`, `mic`, `library_music`, `music_note`; guitar: a small SVG of our own.
  The dots are first guesses from the papers, adjusted after trying them on your tracks.
- **Speed**: Fast / Medium / Slow, with a time for a 3-minute song on your GPU (measured while building).
- The same card is used in the Models manager.
- The sidebar's model row shows the generation settings the notes were made with (read only).

## 5. The Models manager

Opened from the main (home) menu, **"Models…"**, and from every "Get more models…" link. A large dialog
with two tabs:

- **Note extraction**: every note model (section 2).
- **Separation**: what the processing chain downloads today, grouped: *Stems* (BS-Roformer SW, vocals
  Mel-Band Roformer), *Clean-up* (crowd, dereverb Mel-Band, De-Echo/De-Reverb, denoise, debleed),
  *Guitar* (lead / rhythm split). New separation models later = one more entry.

Per model a card: name, what it's for (note models: the picker card's icons, dots, speed), licence,
**size** (approximate before installing, the real size on disk after), and its state:
- **Not installed**: Install. Downloading: progress bar + Cancel (a background job like the others; a
  half file is kept as `.part` and removed on cancel).
- **Installed**: Delete (asks first; not while a job uses it).
- **Needs access** (MuScriptor): a link to its Hugging Face page to accept the licence + the token field.

A **Hugging Face token** field at the top of the Note extraction tab (only needed for gated models),
saved in `models/store.json` (the `models/` folder is git-ignored).

Elsewhere:
- **Processing page**: step options whose model isn't installed are greyed out with "Not installed -
  Models…"; a saved chain using one can't run and says which model to install.
- **Calculate notes** with nothing but Basic Pitch: works, and the dialog points to the manager.

## 6. Files

```
models/                          (git-ignored, as now)
  store.json                     Hugging Face token
  <model files>                  as now; multi-file models in a folder of their own (models/muscriptor-medium/)
tracks/<id>/
  notes_instruments.json         (new) instrument switches
  notes_generation.json          (new) per note model: the generation settings it last ran with
  notes/raw.npz                  + the instrument names (note-list models)
  notes/notes.json               {"instruments": [...], "notes": [...]}
```

## 7. Code

```
core/model_store/
  catalog.py        every downloadable model: id, kind (notes / separation), group, name, description,
                    files (name, url, approx size), licence, gated (Hugging Face repo), good for, speed
  store.py          installed?, size on disk, download (streamed, progress, cancel, token for gated),
                    delete, the token (store.json)
core/notes/
  instruments.py    families, colours, the switches (load / save / is_on)
  note_models.py    + generation dataclass, good_for, speed, catalog ids per model; only installed ones listed
  crepe.py          torchcrepe: compute / save / load / create + settings
  gaps.py           (exists) also Kong: the same network + note picking, only other weights (hFT: its own)
  kong.py, hft.py, hft_model.py
  note_list.py      MT3 family + MuScriptor: shared raw format (note list) + filters + settings
  mt3.py, muscriptor.py
  merge.py, cleanup.py   + per-instrument duplicates
core/models/note.py      + instrument
core/actions/notes.py    + instruments in notes.json, switches, generation settings saved
core/processing/steps/*  + catalog ids per step; "not installed" check before running
gui/shared/model_card.py         the manager card + the good-for / speed row shared with the picker
gui/shared/models_dialog.py      the Models manager
gui/static/guitar.svg
gui/pages/home/components/project_header.py   + "Models…"
gui/pages/track/components/notes_dialog.py     installed only, generation settings, "Get more models…"
gui/pages/track/components/notes_tab/          + instruments section, colours per instrument, hover
gui/pages/process/…                            + "not installed" options
gui/jobs.py                                    + model downloads, generation settings to the notes job
```

## 8. Phases

1. **Instruments**: `instrument` on notes, `notes.json` with the instrument list, families, switches
   (file + sidebar section), per-instrument merge, colours in the piano roll + hover. Works with GAPS /
   Basic Pitch already (one instrument each).
2. **Models manager**: catalogue + store (download with progress / cancel, delete, sizes, token), the
   dialog with both tabs filled with today's models, "Models…" in the home menu; pickers show only
   installed models ("Get more models…"); the processing page's "not installed".
3. **Picker cards + generation settings**: good-for icons and dots, speed, the shared card (dialog +
   manager), generation settings in the dialog, saved and shown read only in the sidebar.
4. **torchcrepe and Kong piano**: raw, region settings, timed and rated.
5. **MT3 family** (mt3-infer: MR-MT3, MT3 PyTorch, YourMT3): note-list raw + settings; drums show up
   switched off. Timed and rated.
6. **MuScriptor**: gated download with the token, sizes, instruments to expect. Timed and rated.
7. **hFT-Transformer**: its network in our code, checkpoint from the release, shares the piano note
   picking with Kong. Timed and rated.
