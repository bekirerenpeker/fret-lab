# FretLab

Turn a guitar recording into notes, sheet music and playable tab, and check every step along the way.

## About

I built FretLab because I kept finding recordings I thought were awesome and wanted to play, but nobody had
made tabs for them. So I tried to build something that gets me the tabs myself.

It turned out to be a good learning tool too. You can practice your playing with the finished tab. Then you can
use the earlier steps to practice reading sheet music, turning notes into tab and learning the fretboard: look
at the notes in the Notes / Quantized tabs or the sheet music, and see how they ended up on the tab. Anyone who
can transcribe notes or recordings into tab will probably do a better job than this tool. Still, it's a good
tool for beginners and at least a good reference for experienced players.

A heads-up: I mostly vibe coded this project. I tried to keep it clean, organized and of good quality, but it
is still vibe coded, and that will show in the code.

## Features

- **Audio cleanup and separation:** split a mix into stems (guitar, vocals, bass, drums, piano, …) and clean
  them up (dereverb, denoise, …) before transcribing.
- **Note extraction** with several AI models to choose from (MuScriptor, MT3 family, piano and guitar models,
  CREPE for single melodies). Results can be tuned per region of the track without running the model again.
- **Rhythm detection:** beats, bars and tempo, with a metronome to check them by ear.
- **Quantizing:** notes snapped onto the beat grid, split into parts. Notes can be hidden or marked as
  harmonics by hand.
- **Sheet music** and **tab**, playable in the app and exportable as PDF.
- **Fretting** that thinks in hand positions and fingers, with a fretboard view of how each passage is played.
- **Playback everywhere:** the audio or a synth of the notes, at any speed.
- **A Models manager**, **Settings** and a **built-in guide** (the **?** button) on every page.
- **Themes:** a light and a dark classic theme plus several well-known palettes.

## Limitations

The results are mostly a **starting point**. With a clean recording of one instrument (and no lead and rhythm
played together) it can get to an almost finished, playable tab. More often you'll use the extracted notes and
tab, plus watching how the person plays in the recording, to get to a perfect tab. Even without much work it gets
you to a good result, though.

- **Lead / rhythm guitar split: the biggest issue.** Most guitar-only songs have a lead and a rhythm part
  (or more guitars), and the openly available models can't reliably split them yet. Other mix-ups are handled
  well by the separation steps (and MuScriptor can even output separate instruments in one go), but this one
  is hard.
- **Muted notes and string hits** aren't separated out by the separation models and usually get detected as
  low bass notes. Hide them by hand in the Quantized tab (quick, but an extra step).
- **Harmonics aren't detected automatically.** The app supports them, but you mark them by hand: detecting them
  reliably is hard and sometimes impossible.
- **Fretting isn't perfect.** It's not an AI guessing a tab; it's an algorithm that considers your hand and
  finger positions, so it doesn't produce meaningless, unplayable tabs. It still has rough edges, and it doesn't
  know which notes matter most, or when to drop a note that would force a huge stretch.
- **Windows only** for now. It might work on other systems, but I've never tried it. There are setup and run scripts
  for Linux (`commands/linux/`), but they're untested too.

## Requirements

- **Windows 10 / 11** (the app window uses Microsoft Edge WebView2, which Windows 11 already has).
- **Python 3.12** (64-bit): [python.org](https://www.python.org/downloads/).
- **Git**: [git-scm.com](https://git-scm.com/download/win). One package (madmom, for rhythm) is downloaded with it.
- **Microsoft C++ Build Tools**: [visualstudio.microsoft.com](https://visualstudio.microsoft.com/visual-cpp-build-tools/);
  in the installer, tick "Desktop development with C++". madmom is built on your machine and needs them.
- **An NVIDIA GPU is recommended.** The AI models (separation and note extraction) are what need it: on a GPU a
  song takes seconds to a few minutes; on the CPU it works, but much slower. The rest of the app doesn't need
  one.
- **Disk space:** about 6 GB for the Python packages, plus the models you download (see
  [Size and what gets installed](#size-and-what-gets-installed)).

## Install and run

1. **Download FretLab:** on GitHub, **Code → Download ZIP** and unzip it, or
   `git clone https://github.com/bekirerenpeker/fret-lab.git`.
2. Open the **`commands\windows`** folder.
3. Double-click **`setup.bat`**. It checks that Python, Git and the C++ Build Tools are installed (and tells you
   what's missing), then installs everything. With an NVIDIA GPU it installs the GPU version of PyTorch,
   otherwise the CPU version. This downloads a few GB and can take a while. You only need to do it once.
4. Double-click **`run.bat`** to start FretLab. Keep its console window open: it closes with the app. Starting
   and closing can take a few seconds.

**Updating:** **`update.bat`** updates yt-dlp, the YouTube downloader. You rarely need it: run it when
downloading from YouTube stops working (YouTube changes often and yt-dlp keeps up with it).

The scripts also work from a terminal. **Linux** (untested): the same three scripts are in `commands/linux/`, run
from a terminal, e.g. `bash commands/linux/setup.sh`, then `bash commands/linux/run.sh`.

On the first start, FretLab creates `settings.json` in its folder (your settings and the last opened project) and
opens on the home page. Download the models you want in **Models…** (in the menu, top right).

## Getting started

1. **New project** (menu, top right): pick an empty folder. A project holds your tracks.
2. **Create track** from a media file or from YouTube.
3. **Process audio** (optional): separate the guitar and clean it up. The results become new tracks.
4. **Calculate notes**, then **Calculate rhythm** (both in the track's menu).
5. Check the **Quantized** tab: hide wrong notes, mark harmonics.
6. **Generate sheet music**, **Calculate fretting**, **Generate tab**.

Every page has a **?** button with a short guide to it, including its shortcuts.

### What I usually do

- **Separation:** BS-Roformer almost every time. The per-stem steps after it mostly don't change much and I
  rarely use them. The useful one is dereverb, and only for vocals (it removes everything else completely).
- **Notes:** almost always MuScriptor. It comes in small, medium and large; I use medium. I haven't tried small or large, so I don't know what results
  they give, e.g. whether small is good enough or how much faster it is. It needs a Hugging Face
  token (the Models manager explains how). The other models aren't as good, and GAPS tends to produce random
  blips. The exception is piano: the piano-specific models (Kong and hFT-Transformer) are very good and faster and probably even
  better than MuScriptor.
- **Quantized:** I go through it looking for false notes. Percussive hits on the guitar sometimes get picked up as
  notes, so I hide them. I also mark any harmonics.
- **Fretting:** look up how the person plays the song (a capo, a different tuning) and set that for better
  fretting. Looking at the tab and picking a capo by your own intuition also helps sometimes.

## Pages and tabs

### Home

![Home page](images/home_page.png)

Your project and its tracks. Create tracks from a media file or YouTube, rename, reorder or delete them, and see
what's running on each. The app reopens your last project when it starts. The menu also has the Models manager
and the Settings.

### Processing

Cleans up a track's audio before transcription and can split it into stems. The steps run in three stages:
before separation (clip, mono / stereo, crowd removal), the separation itself, and per stem (dereverb, noise /
bleed, noise gate, normalize). **Preview** plays a few seconds of a step's result so you can compare settings
before running the whole track. Every result is saved as a new track, so the original is never touched.

### Audio

![Audio tab](images/audio_tab.png)

The track's waveform and its **regions**: stretches of the track (a strummed intro, a picked solo) that get their
own settings in the later tabs.

### Notes

![Notes tab](images/notes_tab.png)

The notes the model found, as a piano roll over the waveform. The settings on the right depend on the model and
apply instantly, without running it again. Play the audio or the notes (synth) to compare them by ear, or
right-click notes to hear them.

### Rhythm

![Rhythm tab](images/rhythm_tab.png)

The beats and bars found in the audio, with the tempo and time signature. Turn on the metronome and play: the
clicks should land on the beats. A rhythm can also be copied from another track (e.g. the mix a stem came from).

### Quantized

![Quantized tab](images/quantized_tab.png)

The notes snapped onto the beat grid: everything after this is made from it. Set the grid per region, split the
notes into parts (e.g. rhythm and lead), and fix things by hand. Hold **H** over notes to mark harmonics, **X**
to hide them (with Shift to undo; the keys can be changed in Settings).

### Sheet Music

![Sheet Music tab](images/sheets_tab.png)

The score, one per part, with playback (speed, loop, metronome, count-in) and PDF export. Tempo changes aren't
supported yet: if the song's tempo changes a lot, playback from the sheet music (and the tab) can sound unusually
fast or slow in places.

### Fretting

![Fretting tab](images/fretting_tab.png)

Where every note is played: a lane per string with the fret numbers, the hand position under it, and a fretboard
showing the hand and fingers at the playhead. Set the tuning, capo and max fret when calculating, and adjust
preferences per region (stay in position, prefer open strings, legato, …). Hard spots and notes that couldn't be
fretted are highlighted.

The hand positions shown are only a guide and aren't that accurate. Keeping track of where the hand is assumed to
be is what makes the tabs more playable and easier, but they're still worth a look for reference.

### Tab

![Tab tab](images/tab_tab.png)

The final tab, with or without standard notation above it. Play it from any note, loop a selection, slow it down
and export it as PDF.

### Models

![Models manager](images/models_modal.png)

Download and delete the AI models. Basic Pitch (notes) and Beat This! (rhythm) are downloaded on the first start;
everything else is your choice. Each card shows what the model is good at, its speed, size and licence. Some
models are gated on Hugging Face: create a free account, accept the model's licence on its page, and paste a read
token at the top.

### Settings

The theme, the playback defaults (synth instrument, speed, metronome volume) and the editing shortcuts. Themes:
Classic (light and dark), Catppuccin, Rosé Pine, Nord, Tokyo Night, Everforest and Kanagawa, most of them in
several variants.

## Size and what gets installed

- **Python packages:** about 6 GB, mostly PyTorch with CUDA. The main ones: NiceGUI and pywebview (the app),
  PyTorch, transformers and onnxruntime (the models), audio-separator, music21, yt-dlp.
- **Models:** downloaded on demand into `models/` from the Models manager, from about 50 MB to a few GB each
  (e.g. BS-Roformer about 0.7 GB, MuScriptor medium about 1.2 GB). Only download the ones you'll use: try them
  out and delete the ones you don't need to save space.
- **Bundled in the repo:** alphaTab (sheet music and tab), a music font and two SoundFonts for playback.

I know that's a lot for a simple tool. The packages and the models take up most of the space, and I hope to bring
it down at some point.

All third-party code, files and their licences are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

FretLab is under the [MIT License](LICENSE). The models it downloads have their own licences, and some of them
(e.g. the MuScriptor and hFT-Transformer weights) are for **non-commercial use only**.
