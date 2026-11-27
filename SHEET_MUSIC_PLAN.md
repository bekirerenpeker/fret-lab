# Sheet music — implementation plan

Turning the quantized notes into standard notation: music21 builds the score and saves it as MusicXML in
the track's folder; a new Sheet Music tab shows it with alphaTab, plays it, and exports it as PDF.
Status: **built (all 5 phases).**

Not tab: no strings / frets here (that is the tab stage, later).

---

## 1. Principles

- **Built from `quantized.json` only** (+ the rhythm for the tempo, the track name for the title).
  Nothing is recalculated: the score is a written-out view of the quantized notes.
- **Generated on request**: "Generate sheet music…" writes the MusicXML; it doesn't change by itself
  when the quantized notes change. Generating again replaces it.
- **Plays what is written**: the player plays the score as notated (one steady tempo), so listening to it
  checks the transfer.
- **Nothing before quantized notes**: the menu item is disabled and the tab shows a message until the
  track has `quantized.json`.

## 2. Files

```
tracks/<id>/
  quantized.json          (exists) input
  rhythm.json             (exists) input, for the tempo
  sheet_music.musicxml    (new) the score, uncompressed MusicXML (also opens in MuseScore, Guitar Pro, ...)
  sheet_music.json        (new) {"settings": {...SheetMusicSettings}} the settings it was generated with,
                          so the dialog opens with them next time
```

## 3. Settings (`SheetMusicSettings`, in the "Generate sheet music…" dialog)

Dataclass with `ui(...)` metadata + help texts, so `settings_form` builds it (with "Reset to defaults");
missing values = defaults.

- **Title** (empty = the track name).
- **Key**: Auto (music21 guesses it from the notes) / a key from a list (C major, A minor, G major,
  E minor, ... all 15 major + 15 minor). Sets the key signature and how notes are spelled (F# vs Gb).
- **Beat written as**: Quarter (3 beats -> 3/4, default) / Eighth (3/8) / Half (3/2) /
  Dotted quarter (2 beats -> 6/8, 4 -> 12/8; for music counted in groups of three).
- **Tempo (BPM, 0 = auto)**: 0 = the median tempo of the rhythm; otherwise this number. In written beats.
  Sets the tempo marking and the playback speed.
- **Voices**: Two (bass + melody, default) / One (everything as chords in one voice).
- **Bass split**: Auto / C3 / D3 / E3 / F3 / G3 / A3 / B3 / C4: where a note counts as bass (see 4.5).
- **Staff**: Guitar (one treble staff, written an octave higher, default) / Piano (treble + bass staff).
- **Free-time rounding**: Sixteenths (default) / Thirty-seconds: how notes in free-time bars are written.

## 4. Building the score (core, music21)

1. **Lengths in written notes**: a beat is `beat_ql` quarter notes (Quarter 1, Eighth 1/2, Half 2,
   Dotted quarter 3/2). Position in the bar = `beat × beat_ql`, length = `length × beat_ql`; exact
   Fractions (music21 takes them as quarterLength).
2. **Bars and time signatures**: one measure per quantized bar, numbered like the Quantized / Rhythm tabs
   (bar 0, -1, ... before bar 1 are written as full bars with rests). Time signature `beats / 4`, `/8`,
   `/2`, or `(3 × beats) / 8` for dotted quarter; a new one only where the beats per bar change.
3. **Free-time bars**: positions and lengths rounded to the chosen rounding (written sixteenths or
   thirty-seconds), at least one step long; notes of the same pitch landing on the same spot become one.
   For the score only: `quantized.json` is unchanged.
4. **Tempo**: one metronome mark at the start, in written beats (a dotted quarter = ... for 6/8).
5. **Voices / staves**:
   - Guitar, Two voices: at each onset, the lowest note is bass if it is below the bass split
     (Auto = G3); bass notes go to voice 2 (stems down), all other notes to voice 1 (stems up).
   - Guitar, One voice: all notes in one voice.
   - Piano: notes below the bass split (Auto = middle C) go to the bass staff, the rest to the treble
     staff, one voice per staff (Voices doesn't apply).
6. **Inside a voice**: notes starting together become one chord; a note (or chord) is cut where the
   next note of the same voice starts (notation can't let it ring over in the same voice), and a chord
   with mixed lengths gets the longest that fits.
7. **music21 notation**: rests fill the gaps, notes crossing a bar line are tied, lengths notation can't
   write in one note (e.g. 5/16) are split into tied notes, triplets get tuplet brackets, beams by the
   time signature.
8. **Key and spelling**: Auto = music21's key analysis on all notes; each pitch is spelled from the key
   (scale notes as in the key, others by the key's sharp / flat side).
9. **Instrument**: Guitar staff = treble clef 8vb, nylon guitar sound (MIDI program 25, "Acoustic
   Guitar (nylon)"); Piano = grand staff, piano sound. alphaTab uses this for playback.
10. **Title** in the score's header; written to `sheet_music.musicxml` (via a temp file).

## 5. The UI

- **Track menu**: "Generate sheet music…", disabled (the reason written under it) until the track has quantized
  notes. Opens a dialog: the settings form (starts from the last-used settings), Cancel / Generate.
  Generating runs in the background (spinner in the dialog); afterwards "Sheet music generated" and the
  Sheet Music tab reloads if it was opened.
- **Sheet Music tab** (fifth tab, after Quantized), built on first open:
  - no quantized notes: message saying they are needed (notes + rhythm, then the Quantized tab);
  - quantized notes but no score: message pointing to "Generate sheet music…" in the track menu;
  - otherwise: the score (alphaTab) with a toolbar above it, nothing else (no waveform, no piano roll):
    - player: play / pause, stop, current position, speed (25 %–200 %), loop the selected bars,
      metronome, count-in, volume; a cursor follows the playing notes and the view scrolls along;
      clicking a note moves the playback position there;
    - view: zoom, layout (Page / Horizontal);
    - Export PDF: a print copy drawn like alphaTab's print view (A4, scale 0.8, systems not split over pages,
      always the page layout) into the app's own page; in the app's window a "Save as" dialog, then
      WebView2 prints the page straight into that PDF (gui/pdf_export.py, the window's js_api); in a normal
      browser its print dialog. (alphaTab's print() opens a popup window, which pywebview doesn't allow.)
- **alphaTab files kept in the project** (works offline): its script, its music font (Bravura) and its
  SoundFont, served by the app; the MusicXML is served from the track's folder by a small route (like the
  track audio).

## 6. Files (code)

```
core/constants.py              + TRACK_SHEET_MUSIC_FILENAME, TRACK_SHEET_MUSIC_SETTINGS_FILENAME
core/sheet_music/
  settings.py                  SheetMusicSettings (= the defaults, ui() metadata + help)
  notation.py                  Quantized + settings + tempo -> music21 Score (sections 4.1-4.10)
core/actions/sheet_music.py    generate_sheet_music (read inputs, build, write MusicXML + settings),
                               load_sheet_music_settings, has_sheet_music
gui/pages/track/components/
  sheet_music_dialog.py        "Generate sheet music…" dialog
  track_header.py              + the menu item (enabled only with quantized notes)
  sheet_music_tab/
    sheet_music_tab.py         messages / score view, reload after generating
    score_view.py, score_view.js   alphaTab: render, player toolbar, zoom / layout, print
gui/static/alphatab/           alphaTab 1.9.0, ES module build (+ worker / worklet) + Bravura font + SoundFont (+ licences)
gui/pages/track/page.py        + the Sheet Music tab
```

New dependency: `music21` (BSD licence, pip). alphaTab: a pinned release, files copied into the project.

## 7. Not in this plan (added when needed)

The tab stage (strings / frets, tab staff), following the original recording's timing (per-bar tempo or
sync to the audio), waveform / piano roll in the Sheet Music tab, a notice when the quantized notes
changed after the score was generated, editing the score.

## 8. Phases

1. **Core**: `SheetMusicSettings`, `notation.py`, `generate_sheet_music`, the two files. Tested from a
   script on Asturias and Clair Obscur with several settings (beat unit, voices, piano staff, key): the
   MusicXML reads back in music21, bar count / time signatures / note count match the quantized notes,
   ties and tuplets present where expected.
2. **alphaTab in the tab**: alphaTab files in the project, the MusicXML route, the Sheet Music tab with
   its messages and the rendered score (zoom, layout).
3. **Generate dialog**: the menu item (enabled only with quantized notes), the settings dialog, generating
   in the background, the settings saved / reopened, the tab reloading.
4. **Player**: play / pause / stop, cursor + scrolling, click-to-seek, speed, loop, metronome, count-in,
   volume.
5. **PDF export**: the print view -> "Save as PDF", checked in the app's window.
