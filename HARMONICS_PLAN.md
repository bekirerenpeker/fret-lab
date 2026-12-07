# Harmonics

Natural harmonics (`<12>`, `<7>`, `<5>`, ...) marked by hand in the Quantized tab, placed by the fretting,
shown in the Fretting tab and written into the tab; fretted (artificial) harmonics for lone notes the frets
don't reach. Plus a small clean-up of the "fit into range" setting.
Status: **built**.

Not here: pinch / tapped harmonics, harmonics on the bass.

---

## 1. Principles

- **Which notes are harmonics: marked by hand, at the quantize step.** It's a fact about how the music is
  played (like the stroke directions), independent of tuning / capo. Detecting it in the audio was tried
  and dropped (section 8).
- **How a harmonic is played: the fretting.** The allowed nodes, the string, the node are fretting choices.
- **The heard pitch stays the note's pitch.** The fretting only decides it is played as a harmonic at a
  string + node. The synth plays what is heard; the tab shows `<node>`.

## 2. Harmonic pitches

A natural harmonic at node fret `n` (counted from the capo) on a string sounds above the open string by:

| node (from the capo) | partial | sounds above the open string |
| --- | --- | --- |
| 12 | 2nd | +12 (octave) |
| 7, 19 | 3rd | +19 (octave + fifth) |
| 5, 24 | 4th | +24 (two octaves) |
| 4, 9, 16 | 5th | +28 (two octaves + major third, ~14 cents flat) |

- Offered nodes (listed by fret): 4, 5, 7, 9, 12, 16, 19, 24. Default on: **5, 7, 12**. A node is only offered when
  `capo + node <= max_fret`.
- Same pitch from two nodes (7 and 19, 5 and 24): the lower node.

## 3. Marking (Quantized tab, `core/quantize/marks.py`)

- Hold **H** and move over notes in the piano roll: they are marked as harmonics; **Shift+H**: unmarked
  (saved when the key is let go). Marked notes have a bright yellow frame with a dark rim. **X** / **Shift+X**
  hide / unhide notes the same way (`quantize_hidden.json`, see below).
- Hidden notes are drawn see-through; with the sidebar's **Hidden notes** switch on (default) they are silent
  and `load_part` leaves them out, so the sheet music, fretting and tab never see them.
- A stored mark moves to the found note of its pitch nearest it (within 0.15 s), so marks survive the notes
  being found again with other notes settings.
- The sidebar's **Harmonics** row: how many notes are marked and a switch (on by default). Off: the marks
  are kept and shown, but the fretting plays every note normally.
- Saved in `tracks/<id>/quantize_harmonics.json`: `{"enabled": bool, "notes": ["<ms>|<pitch>", ...]}`, keyed
  by the found note (notes.json) nearest the quantized note (same pitch, within 0.15 s), so the marks survive
  quantizing again. Quantizing sets `QuantizedNote.harmonic`; the marks are part of the quantize fingerprint,
  the switch part of the fretting's.

## 4. Setup (the "Calculate fretting…" dialog)

- **Fit into range**: only a checkbox; the range is the lowest open string .. the highest string at the max
  fret (after capo and transpose). Harmonics (natural and fretted) are not moved.
- **Allowed** harmonics: one checkbox per offered node; nodes past the max fret are hidden.
- **Fretted harmonics**: a switch, off by default (section 6).

## 5. Placing (`core/fretting/fretting.py`)

- A marked note (harmonics on) gets its (string, node) options where an allowed node sounds its pitch, fret =
  node. A marked note no allowed node sounds is played normally. It may still be played fretted, at a high
  cost (`W_NOT_HARMONIC`, below leaving a note out).
- A harmonic **doesn't press** a string: it takes the string and needs the hand near the node (counts for the
  position / stretch, not as a fretted finger or barre). Costs per node: low for 12, a bit more for 7, 5,
  much more for the others. It rings like an open string.
- `FrettedNote.harmonic`: the node (None = a normal note).

## 6. Fretted harmonics

Fret at `f` (from the capo), touch 12 frets above, pluck: sounds an octave above the fretted note.
- Only with the switch on, for **a lone note** (no other note within 0.4 s before / after, none with it)
  that no allowed natural harmonic sounds, with `f` on the neck (the touch point may be past it, over the
  soundhole), at a high cost (picked only where the note would be left out otherwise).
- `FrettedNote.artificial`.

## 7. Showing it

- **Fretting tab**: `<12>` on its string (fretted harmonics `<f>` in blue); the hover says which; the
  fretboard shows a diamond on the node's wire (fretted: the pressed dot + a diamond at the touch point).
  The sidebar counts both.
- **Tab**: natural: `<technical><harmonic><natural/></harmonic>…<fret>node</fret>` (alphaTab plays the
  harmonic's pitch). Fretted: the note written at the fretted pitch with `<harmonic><artificial/><base-pitch/>`
  plus a chord note an octave up, diamond head, `<touching-pitch/>` (alphaTab plays the fret + 12).

## 8. Audio detection (tried, dropped)

Tested on Clair Obscur bars 27–29 (5 known harmonics): the tone (partial 1 against 2..6, windows from the
attack up to 450 ms), pick noise, ring, the open string's leftover partials (x0.5, x1.5) in the first 30–60 ms
(Reboursière et al., NIME 2012), the attack waveform shape and double onsets (Stefani & Turchet 2025). None
separated the harmonics from fretted notes in a full recording (those methods rely on per-string pickups).
A trained model on labeled examples (the marks could become its data) is the remaining option.
