# Playback: live SoundFont synth, speed control, click to hear a note — implementation plan

The shared player (`gui/pages/track/components/audio_tab/audio_view.js`, used by every track tab) gets a live
SoundFont synth instead of the pre-rendered one, an instrument choice, a speed control that works live for
the audio track and the synth, and notes you can click to hear.
Status: **built** (all 3 phases; spessasynth 4.4.12; the alphaTab fallback is only built if it doesn't run in the app).

Not now: a better time-stretch than the browser's (only matters around 0.5x), the sheet music tab's player
(alphaTab already has its own; it only gets the same speed choices if it lacks them), a synth for the
Process page.

---

## 1. Principles

- **One timeline.** The playhead is the time of whatever is playing (the audio track or the synth). The
  rolls, the waveforms, the metronome all follow it, so audio, notes on screen and synth line up at any speed.
- **Nothing pre-rendered.** The synth plays the notes live (scheduled as it goes), so speed, instrument and
  changed notes apply at once, with no render wait.
- **Speed keeps the pitch**, for both: the synth just plays the notes later; the audio track uses the
  browser's pitch-keeping playback (the same as YouTube's speed control).
- **Offline.** Everything ships with the app (the GeneralUser GS SoundFont in `gui/static/soundfont`, ~30 MB; it replaced alphaTab's tiny `sonivox.sf2` for better instruments).

## 2. The synth

- **Engine**: a SoundFont synth library vendored into `gui/static/` (`spessasynth_lib`: SF2 player in an
  AudioWorklet with a MIDI sequencer that has a live playback rate, seeking and a precise current time).
  Checked first in phase 1 that it runs in WebView2 offline with `sonivox.sf2`; if not: alphaTab's own synth
  (already shipped) playing a MIDI file built from the notes.
- **What it plays**: the notes the tab gives it now (`synth_notes`: start, end, pitch, velocity), turned into
  a MIDI sequence in the browser (one channel, the chosen instrument). New notes (recalculated, a harmonic
  marked, ...) replace the sequence and it carries on from where it is.
- **Instruments**: a picker on the player: Piano, Nylon guitar, Steel guitar, Electric guitar (clean), Bass
  (fingered), Synth (a simple lead, closest to today's sound). Default: Nylon guitar; the choice is remembered
  (app-wide, like the other player settings).
- **Removed**: the wavetable renderer (`renderNotes`) and the synth buffer.

## 3. The audio track

- Played by the browser's audio player (an `<audio>` element on the track's audio file, `preservesPitch` on),
  routed through the Web Audio graph as now, so the per-channel mute (ChannelLanes) keeps working.
- The waveforms still come from the decoded audio, as now.
- **Removed**: playing the decoded buffer with a buffer source.

## 4. Speed

- On the player bar of every tab that has the player: a speed control: 0.25x to 1.5x, steps of 0.05, with
  quick picks (0.5x, 0.75x, 1x). Changeable while playing, applies at once.
- Applies to the audio track (playback rate, pitch kept) and the synth (sequence rate); remembered app-wide.
- Times shown (the time readout, seeking) stay track time.

## 5. Keeping it in sync

- The playhead each frame = the playing source's current time (the audio element's, or the sequencer's).
- Switching audio <-> synth, seeking, changing speed: the other source is set to the same track time first.
- **Metronome**: no longer a rendered click track: clicks scheduled live a little ahead on the audio clock,
  from the beats and the playhead (a beat at track time b sounds at now + (b - t) / speed). Works with
  either source and any speed; its on / off and volume stay.

## 6. Click a note to hear it

- **Notes tab, Quantized tab** (piano roll) and **Fretting tab** (tab roll: a fret number): a click on a note
  plays it with the chosen instrument, as long as it is (at most 2 s), at the current speed. A drag (moving
  the view) is not a click.
- Plays on its own channel, so it works while playing too.
- The roll sends it up as an event (pitch, seconds, velocity); the player plays it. The fretting tab's
  harmonics play at the pitch they sound at.
- **Showing which note it was**, while it sounds (then fading):
  - the note lights up in the roll (a bright glow / outline); in the Fretting tab its string and fret also
    light up on the fretboard above, as during playback;
  - a small label next to it with its name: "A3" (Notes, Quantized), "A3 · string 3, fret 2" (Fretting;
    harmonics: "<12>").
  Several clicked quickly: each shows its own until it ends.

## 7. Phases

1. **Synth engine** (built): vendor the library, check it with `sonivox.sf2` in WebView2, the live synth replacing
   the rendered one in the Notes, Quantized and Fretting tabs; the instrument picker.
2. **Audio + speed + sync** (built): the audio track through the audio element, the speed control, the playhead from
   the playing source, the live metronome.
3. **Click to hear** (built): in the three rolls, with the note lit up and its name shown while it sounds.
