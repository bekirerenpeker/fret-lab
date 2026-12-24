"""The guides: a ? button in each page's header (and the Models dialog) opens a short guide for what is shown
(on a track page: the open tab) on the right: what it is for, what is what, and its shortcuts (the editing
shortcuts as set in the Settings)."""

from collections.abc import Callable
from dataclasses import dataclass, field

from nicegui import ui

from gui import settings


@dataclass(frozen=True)
class Guide:
    title: str
    text: str  # markdown
    shortcuts: Callable[[], list[tuple[str, str]]] = field(default=lambda: [])  # [(keys, what it does)]


def _player() -> list[tuple[str, str]]:
    return [
        ("Space", "Play / pause"),
        ("Drag (left button)", "Move through the track (the red line is the playhead)"),
        ("Mouse wheel", "Zoom in / out"),
    ]


def _notes_playable() -> list[tuple[str, str]]:
    return _player() + [
        ("Right-click a note", "Hear it"),
        ("Hold the right button and move", "Hear every note you pass over (drag down a chord to strum it)"),
    ]


def _quantized() -> list[tuple[str, str]]:
    h, x = settings.harmonic_shortcut(), settings.hide_shortcut()
    return _notes_playable() + [
        (f"Hold {h} and move over notes", "Mark them as natural harmonics"),
        (f"Hold Shift+{h} and move over notes", "Unmark them"),
        (f"Hold {x} and move over notes", "Hide them"),
        (f"Hold Shift+{x} and move over notes", "Unhide them"),
    ]


def _score() -> list[tuple[str, str]]:
    return [
        ("Click a note", "Play from there"),
        ("Drag across notes", "Select bars (Loop plays only them; Stop goes back to their start)"),
    ]


GUIDES: dict[str, Guide] = {
    "home": Guide(
        "Projects and tracks",
        """
A **project** is a folder that holds tracks. The app opens the last project again when it starts.

A **track** is one piece of audio you work on. Make one with **Create track from media** (an audio or video
file) or **Create track from YouTube…** in the menu (top right).

**On a track card:** the pencil renames it, the bin deletes it, the arrow opens it. A badge shows what is
running on it (processing, notes, rhythm).

**The menu** also has the **Models…** manager (download the AI models) and the **Settings…** (theme, playback,
shortcuts).

**The usual way through a track:** Process audio (optional: separate the guitar, clean it up) → Calculate notes →
Calculate rhythm → check the Quantized tab → Generate sheet music / Calculate fretting → Generate tab. Every step
is in the track's menu.
""",
        lambda: [("Drag a track's handle", "Reorder the tracks")],
    ),
    "process": Guide(
        "Processing the audio",
        """
Cleans up the audio before the notes are found, and can split it into **stems** (guitar, vocals, drums, …).
Every result is saved as a new track, so the original stays as it is.

**Before separation:** steps on the whole mix: clip a part of it, mono / stereo, crowd removal.

**Separation:** the model that splits the mix into stems.

**Per stem:** steps for each stem on its own: dereverb, noise / bleed removal, noise gate, normalize.

Switch steps on, pick their model and settings, then **Run**. **Preview** plays a short piece of a step's result
at the playhead, so you can compare settings before running the whole track. Processing keeps going when you
leave the page.
""",
        _player,
    ),
    "Audio": Guide(
        "Audio tab: regions",
        """
The track's waveform, one lane per channel (the speaker button mutes a channel).

**Regions** (right) are stretches of the track with their own settings in the later tabs (notes, quantizing,
fretting), e.g. a strummed intro and a picked solo. The **Base** region covers the whole track; regions higher in
the list win where they overlap. Add one with **+**, set its start / end by typing a time or with the target
button (= the playhead), drag to reorder, change its colour by clicking its swatch.
""",
        _player,
    ),
    "Notes": Guide(
        "Notes tab: the notes found",
        """
The notes the model found in the audio, as a **piano roll** (time left to right, pitch bottom to top), on top of
the waveform. Find them with **Calculate notes…** in the track menu (pick the model there).

**Note settings** (right), per region: they depend on the model (e.g. how sure it must be about a note).
Changes show at once, without running the model again. Models that tell instruments apart list them: switch off the ones you don't
want. **Cleanup** runs on the whole track after the regions are merged.

The player can play the audio or the notes (**synth**, toggle left of play): compare them by ear.
""",
        _notes_playable,
    ),
    "Rhythm": Guide(
        "Rhythm tab: beats and bars",
        """
The beats (thin lines) and bars (thick lines, numbered) found in the audio. Find them with **Calculate rhythm…**
in the track menu; it can also copy the rhythm from a track of the same length (e.g. the mix a stem came from).

Turn on the **metronome** (clock button) and play: the clicks should sit on the beats. If they don't, calculate
again with other settings: put the tempo range around the real tempo, set the beats per bar, or let the tempo
change more freely. The line under the lanes shows the beats per bar and the tempo at the playhead.
""",
        _player,
    ),
    "Quantized": Guide(
        "Quantized tab: notes in bars and beats",
        """
The notes snapped onto the rhythm's grid: what the sheet music, fretting and tab are made from. Bars tinted
orange fit the grid badly (notes moved a lot, or merged).

**Quantize settings** (right), per region: the finest grid, triplets, how notes snap, free time (no snapping,
for rubato parts).

**Parts:** split the notes into e.g. rhythm and lead guitar; each part gets its own sheet music, fretting and tab.
Switched-off parts are left out. **Stroke directions:** down / up arrows on strums.

**Harmonics / Hidden notes:** mark notes by hand (keys below). Marked harmonics get a yellow frame and are played
as natural harmonics by the fretting. Hidden notes are drawn see-through, stay silent and are left out of
everything after this tab. The switches turn each on / off without losing the marks.
""",
        _quantized,
    ),
    "Sheet Music": Guide(
        "Sheet Music tab",
        """
The score written from the quantized notes (one per part). Make it with **Generate sheet music…** in the track
menu (title, key, tempo, voices, staff, …). A notice shows when the notes changed since: generate it again.

The bar above it plays the score (speed, loop, metronome, count-in) and switches the layout (pages /
one long horizontal line) and zoom. **Export PDF** saves it as a PDF.
""",
        _score,
    ),
    "Fretting": Guide(
        "Fretting tab: where each note is played",
        """
Where on the neck each note is played: one lane per string (highest on top) with the **fret number** at each
note, a faint bar for how long it rings, and the **hand position** below (from fret – to fret). Calculate it with
**Calculate fretting…** in the track menu (tuning, capo, max fret, harmonics, …).

**The fretboard** on top shows the hand at the playhead: the frets it covers, the fingers (numbered dots; faint:
held down but not sounding), barres, and the strings sounding (orange: just played, blue: still ringing).

**Marks:** `<12>` natural harmonic, blue number: fretted harmonic, h / p / slide between two notes. Red triangles
above the strings are notes that couldn't be fretted (out of range or too many at once). Bars tinted red are hard
to play. **Preferences** (right), per region: avoid moving the hand, prefer open strings / low positions, the max
stretch, legato, let notes ring.
""",
        lambda: _notes_playable() + [("Hover a fret number", "What the note is and how it is played")],
    ),
    "Tab": Guide(
        "Tab tab",
        """
The tab written from the fretting (one per part), with the standard notation above it or the tab alone (with the
rhythm under the fret numbers). Make it with **Generate tab…** in the track menu. A notice shows when the
fretting changed since: generate it again.

The bar above it plays the tab (speed, loop, metronome, count-in) and switches the layout, zoom and rest
symbols. **Export PDF** saves what is shown as a PDF.
""",
        _score,
    ),
    "models": Guide(
        "Models",
        """
The AI models FretLab runs, downloaded once into the app's `models` folder. **Note extraction** models find the
notes (pick one per track in **Calculate notes…**); **Processing** models split and clean the audio (Process
audio); the **Rhythm** model finds the beats. Basic Pitch and the rhythm model are downloaded on the first start.

Each card says what the model is good at, how fast it is, its size and its **licence**: some are for
non-commercial use only. A few are **gated** on Hugging Face: make a free account, accept the model's licence on
its page (the card links it), then paste a **read token** into the field at the top.

Deleting a model keeps everything made with it; only running it again needs it back.
""",
    ),
}


def open_guide(key: str) -> None:
    guide = GUIDES[key]
    with (
        ui.dialog().props("position=right full-height") as dialog,
        ui.card().classes("w-[30rem] max-w-full h-full no-wrap gap-2").style("overflow-y: auto"),
    ):
        with ui.row().classes("w-full items-center no-wrap"):
            ui.icon("help_outline", size="sm").classes("text-primary")
            ui.label(guide.title).classes("text-lg font-bold")
            ui.space()
            ui.button(icon="close", on_click=dialog.close).props("flat round dense")
        ui.markdown(guide.text.strip()).classes("w-full")
        shortcuts = guide.shortcuts()
        if shortcuts:
            ui.label("Shortcuts").classes("text-base font-bold mt-2")
            ui.separator()
            with ui.grid(columns="auto 1fr").classes("w-full gap-x-4 gap-y-1 items-center"):
                for keys, what in shortcuts:
                    ui.label(keys).classes("font-mono text-sm text-soft")
                    ui.label(what).classes("text-sm")
    dialog.on("hide", dialog.delete)
    dialog.open()


def guide_button(key: str | Callable[[], str]) -> ui.button:
    """The ? button opening a guide: key in GUIDES, or a function giving it when clicked (the open tab)."""
    return (
        ui.button(icon="help_outline", on_click=lambda: open_guide(key() if callable(key) else key))
        .props("flat round dense")
        .tooltip("Guide")
    )
