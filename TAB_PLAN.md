# Tab — implementation plan

Turning the fretting into a normal guitar tab sheet: music21 builds the score again with the string and
fret of every note, saved as MusicXML in the track's folder; a new Tab tab shows it with alphaTab (tab +
notation, or tab only), plays it from the tab, and exports it as PDF. Works like the Sheet Music tab.
Status: **built (all 4 phases).** Work through the phases at the bottom in order, one at a time.

Not in this step: let-ring markings, fingering numbers, chord names / chord diagrams, hand-position text,
hammer-ons / slides / bends / vibrato (the fretting doesn't have them either).

---

## 1. Principles

- **Only the end product**: the tab is what you play. Notes the fretting left out are not in it (no red
  marks, no notes of any kind for them); the Fretting tab is where problems are shown.
- **Built from `fretting.json`** (+ the rhythm for the tempo, the track name for the title): the same notes
  as the score (the fretting already uses `score_notes()`), with their string and fret. Nothing is
  recalculated.
- **Generated on request**: "Generate tab…" in the track menu, with a dialog. Not automatic. Generating
  again replaces it. An out-of-date notice says when it no longer matches (section 6).
- **Plays from the tab**: alphaTab works out the pitch it plays from string + fret + tuning (+ capo), not
  from the written note, so a wrong fret / tuning is heard. Same player, synth and metronome as the Sheet
  Music tab.
- **Nothing before a fretting**: the menu item is disabled and the tab shows a message until the track has
  `fretting.json`.

## 2. Files

```
tracks/<id>/
  fretting.json      (exists) input: notes with string / fret, the setup (tuning, capo, strings), the
                     notation settings whose notes were used
  rhythm.json        (exists) input, for the tempo
  tab.musicxml       (new) the tab, uncompressed MusicXML (also opens in MuseScore, Guitar Pro, ...)
  tab.json           (new) {"settings": {...TabSettings}, "fingerprint": "..."}: what it was generated
                     with, so the dialog opens with them next time and the notice can tell
```

## 3. Settings (`TabSettings`, in the "Generate tab…" dialog)

Dataclass with `ui(...)` metadata + help texts, so `settings_form` builds it (with "Reset to defaults").
The first time, the values come from the sheet music's last-used settings (defaults if never generated).

- **Title** (empty = the track name).
- **Key**: Auto / a key from the list (as the sheet music). The key signature of the notation staff and
  how its notes are spelled.
- **Tempo (BPM, 0 = auto)**: the tempo marking and the playback speed; 0 = the rhythm's median tempo.

Not here, because the fretting was calculated on those exact notes: voices, bass split, beat unit,
free-time rounding, staff. They come from the notation settings stored in `fretting.json` (changing them
= generate the sheet music again, then calculate the fretting again).

## 4. Building the tab (core, music21)

1. **Same build as the score**: `build_score` (notation.py) gets an optional fretting. With it, it keeps
   only the score notes that were fretted (matched by start + pitch; left-out ones dropped) and puts their
   string and fret on each note (music21 `StringIndication` / `FretIndication` -> MusicXML
   `<technical><string>/<fret>`), also inside chords. Bars, time signatures, ties, two voices (bass stems
   down), rests, key spelling: unchanged.
2. **The instrument**: MusicXML `staff-details` with the number of lines (4-7), the tuning of every string
   (`staff-tuning`, from the setup) and the capo (`<capo>`). Written by music21 if it can; otherwise added
   to the XML directly after export (checked in phase 1).
3. **Guitar**: treble clef 8vb, nylon guitar sound (as the sheet music). **Bass** (4 / 5 strings): bass
   clef 8vb (bass is written an octave higher), an electric bass sound.
4. **Header**: the title (movement name only, as the sheet music); tuning and capo shown at the start by
   alphaTab (checked in phase 2).

## 5. The UI

- **Track menu**: "Generate tab…" after "Calculate fretting…", disabled until the track has a fretting
  (reason under it: "Needs a fretting: use Calculate fretting… first"). Dialog: the settings (section 3),
  Cancel / Generate, runs in the background with a spinner; afterwards "Tab generated" and the tab reloads
  if it was opened.
- **Tab tab** (after Fretting), built on first open; messages when there is no fretting / no tab yet.
  Otherwise the Sheet Music view (the same `ScoreView`, pointed at `/track-tab/{id}`):
  - the same toolbar: play / pause, stop, position, speed 25-200 %, loop + clear selection, metronome,
    count-in, volume, zoom, page / horizontal, Export PDF (same WebView2 PDF, file name from the title);
  - **plus a switch: Tab + notation / Tab only** (live, no regenerating). Tab + notation: the notation
    staff above the tab staff, the tab as plain fret numbers. Tab only: stems and beams under the numbers,
    so the rhythm can be read. The PDF prints what is shown. Remembered per page while it is open.
  - the same synth (alphaTab's sound font) and metronome; the cursor follows the playback.

## 6. Out-of-date notice

- `tab.json` stores the fingerprint (`core/fingerprint.py`) of `fretting.json`, `rhythm.json` (tempo), the
  settings and the title used.
- Opening the tab compares it with the inputs now:
  - **the fretting itself is out of date** (`fretting_out_of_date`): "The fretting is out of date: calculate
    it again in the Fretting tab" (generating the tab from it would copy the old result);
  - **else the tab is out of date** (fretting / rhythm / settings / title changed since): "The fretting or
    settings changed since this was made" + **Generate again** (the last-used settings, no dialog).
- A tab without a fingerprint counts as out of date.

## 7. Files (code)

```
core/constants.py                  + TRACK_TAB_FILENAME, TRACK_TAB_SETTINGS_FILENAME
core/tab/settings.py               TabSettings (ui() + help)
core/tab/musicxml.py               after the export: string / fret marks -> <string>/<fret> (also on tied
                                   pieces), <staff-details> (lines, tuning, capo)
core/sheet_music/notation.py       build_score(..., fretting=None): fretted notes only, string / fret,
                                   staff-details (lines, tuning, capo), bass clef / sound for bass
core/actions/tab.py                generate_tab, has_tab, tab_file, load_tab_settings, tab_out_of_date
gui/pages/track/components/
  tab_dialog.py                    "Generate tab…"
  track_header.py                  + the menu item
  sheet_music_tab/score_view.py/js + which file to show, the Tab + notation / Tab only switch (tabs only)
  tab_sheet_tab/tab_sheet_tab.py   messages / view / out-of-date notice
gui/pages/track/page.py            + the Tab tab, reloads after generating
```

## 8. Phases

1. **Core**: `TabSettings`, the tab build (fretted notes only, string / fret, staff-details, bass), writing
   `tab.musicxml` + `tab.json`. Checked from a script on Asturias, Clair Obscur and a capo / Drop D / bass
   case: the XML has string / fret on every note, the tuning, the capo, no left-out notes.
2. **The Tab tab**: the route, `ScoreView` showing the tab, the Tab + notation / Tab only switch (rhythm
   under the tab in Tab only), player and PDF export working as in Sheet Music. Checked in the app: tuning
   and capo shown, playback from the frets (with the capo).
3. **Generate dialog**: the menu item (enabled only with a fretting), the settings dialog (first time from
   the sheet music settings), generating in the background, the settings saved / reopened.
4. **Out-of-date notice**: the fingerprint, both notices, "Generate again".
