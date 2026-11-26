# Rhythm â€” implementation plan

Finding the beats and bars of a track, shown in its own tab, with a metronome during playback.
Status: **built (all 5 phases).**

Kept separate on purpose: nothing in the Audio or Notes tab changes. Notes and rhythm only come
together later, in the intermediate (sheet music) step.

---

## 1. What is extracted

The beat tracker (**Beat This!**, CPJKU 2024, PyTorch) returns two lists of times (seconds):

- **beats**: every beat, e.g. `[0.51, 0.98, 1.46, 1.93, ...]` (not evenly spaced: tempo changes are followed);
- **downbeats**: the beats that start a bar (a subset of beats).

Everything else is derived from them:
- **bars**: from one downbeat to the next; numbered 1, 2, 3, ...
- **beats per bar** (time signature): number of beats between downbeats (3 -> 3/4);
- **tempo**: from the beat spacing (a curve over the song, shown as the BPM around the playhead).

## 2. Files

```
tracks/<id>/rhythm.json
  {
    "beats": [...], "downbeats": [...],
    "settings": {...},            the settings it was calculated with
    "calculated_on": "<track id>" the track it was calculated on (this one, or the one it was copied from)
  }
```

## 3. Settings

Tested in phase 1 (`core/rhythm/settings.py`, `RhythmSettings`, help texts included, so `settings_form`
builds the dialog with its "Reset to defaults" button):
- **Steady tempo** (on): madmom's DBN after the model: a gradually changing tempo and the same number of
  beats in every bar. Off: the model's raw peaks (uneven bars, tempo can jump to double / half);
- **Beats per bar**: Auto (3 or 4), 2..7;
- **Min / Max BPM** (55 / 215): picks which level is counted as the beat; put it around a known tempo;
- **Tempo changes**: Free / Normal / Steady / Constant (madmom's transition_lambda 10 / 100 / 1000 / 10000).

## 4. Calculate / copy (track header)

Track menu -> **"Calculate rhythmâ€¦"** opens a dialog:
- the settings form;
- **Calculate**: runs on this track in the background;
- **Copy from another trackâ€¦**: a list of the tracks with the **same duration** as this one (others are hidden:
  their beats wouldn't line up, e.g. a clipped track). Picking one:
  - it has a rhythm: copied here;
  - it has none: calculated on that track with the dialog's settings, saved on both tracks.

Background job like "Calculate notes": job kind `"rhythm"` in `gui/jobs.py`, progress + cancel (with
confirmation) in the track header, home page badge, nothing written on failure / cancel.
Running it again overwrites the old rhythm.

## 5. Rhythm tab

A third tab, **Rhythm**, next to Audio and Notes:
- the channel lanes (waveform) with **beat lines** (thin, faint) and **bar lines** (strong, bar number on top);
- the player row: metronome toggle, play / pause, time, slider, duration;
- an info line: beats per bar, tempo around the playhead (BPM);
- before a rhythm was calculated: a message pointing to "Calculate rhythmâ€¦" in the track menu.

The lines are drawn by the rhythm tab's own component, following the shared view (pan / zoom) like the
waveforms; the Audio and Notes tabs are not touched.

## 6. Metronome

- A toggle left of play / pause (rhythm tab only), with a tooltip; a volume slider next to it.
- The browser renders a click track as long as the song (higher click on downbeats, lower on beats) and plays
  it **together with** the audio (the synth replaces the audio; the metronome is mixed on top).
- Re-rendered when the rhythm changes. Other sounds can come later.

## 7. Files (code)

```
core/rhythm/
  settings.py        RhythmSettings (= the defaults, ui() metadata + help)
  beats.py           run Beat This! on audio -> beats, downbeats
core/models/rhythm.py  Rhythm dataclass (beats, downbeats, settings, calculated_on) + bars / beats per bar / tempo helpers
core/actions/rhythm.py calculate_rhythm, copy_rhythm, load_rhythm, tracks_with_same_timing
gui/jobs.py            + "rhythm" job kind
gui/pages/track/components/
  track_header.py      + "Calculate rhythmâ€¦" + dialog
  rhythm_tab/
    rhythm_tab.py      layout
    beat_lines.py/.js  beat / bar lines over the lanes (follows the shared view)
    (metronome: in the rhythm tab's player, click track rendered like the synth)
```

## 8. Not in this plan (added when needed)

Manual fixes (double / halve tempo, shift the bar start, dragging beats), beat lines in other tabs,
other metronome sounds, combining notes and rhythm (the intermediate step).

## 9. Phases

1. **Beat tracking test**: install Beat This! (watch that torch stays the cu128 build), `core/rhythm/beats.py`,
   tested from a script on Asturias (and a calmer piece): speed, the beats / downbeats found, tempo and beats
   per bar; see which settings it really has.
2. **Core**: `RhythmSettings`, `Rhythm` model + helpers, `rhythm.json`, `calculate_rhythm`, `copy_rhythm`
   (incl. calculating on the source track), `tracks_with_same_timing`. Tested from a script.
3. **Calculate in the app**: "rhythm" job kind, "Calculate rhythmâ€¦" dialog (settings, Calculate, Copy from
   another trackâ€¦), header progress + cancel, home badge.
4. **Rhythm tab**: lanes with beat / bar lines + bar numbers, player, info line, "not calculated yet" message.
5. **Metronome**: toggle + tooltip + volume, click track rendering, mixed with the audio, re-render on change.
