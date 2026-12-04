"""Preview calculation: one at a time, results kept per card so page rebuilds don't lose them.

A preview runs the chain on a few seconds around the playhead (padded on both sides for the models'
context) up to its card. Every card it goes through gets its result as well, and a preview starts from the
closest card above it whose result is still up to date (instead of from the audio). Results are kept in
memory (padded, so cards below can start from them) for one track at a time.

A card's preview is out of date ("stale") when its settings or those of a card above it changed
(preview_signature), or a later preview was taken at another time (every preview of the track then is).
Stale previews can still be played.

Preview WAVs (the part heard) live in a temp folder for the session (overwritten per card, removed on exit).
"""

import atexit
import copy
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import soundfile as sf
from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app, run

from core.actions.processing import (
    PathSlot,
    PreviewWindow,
    is_running_slot,
    preview_path,
    preview_run,
    preview_signature,
    preview_window,
)
from core.processing.models import AudioItem, ChainConfig
from core.processing.runner import PreviewTarget, Resume
from gui import jobs

_folder = Path(tempfile.mkdtemp(prefix="fretlab-previews-"))
atexit.register(shutil.rmtree, _folder, True)

PreviewKey = tuple[str, str, str | None]  # (track id, slot id, stem or None)
PreviewOutput = tuple[str, str]  # (labels text for the tooltip, url)


@dataclass
class Preview:
    signature: str  # preview_signature when it was made
    window: PreviewWindow
    items: list[AudioItem]  # the card's outputs, padded (cards below start from them)
    outputs: list[PreviewOutput]  # what is played


previews: dict[PreviewKey, Preview] = {}
_windows: dict[str, PreviewWindow] = {}  # track id -> the window of its latest preview
busy = False
_calculations = 0  # part of every url, so the browser never plays an old cached file


@app.get("/preview-audio/{name}/{file}")
def _preview_audio(name: str, file: str) -> FileResponse:
    path = (_folder / name / file).resolve()
    if path.parent.parent != _folder.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="Preview not found")
    return FileResponse(path, media_type="audio/wav")


def preview_state(track_id: str, config: ChainConfig, slot_id: str, stem: str | None) -> tuple[list[PreviewOutput], bool]:
    """A card's preview outputs (none yet: []) and whether they are out of date."""
    preview = previews.get((track_id, slot_id, stem))
    if preview is None:
        return [], False
    stale = preview.window != _windows.get(track_id) or preview.signature != preview_signature(config, slot_id, stem)
    return preview.outputs, stale


def _folder_name(track_id: str, slot_id: str, stem: str | None) -> str:
    return f"{track_id}_{slot_id}_{stem or 'all'}"


def _run(
    project_folder: str,
    track_id: str,
    config: ChainConfig,
    target: PreviewTarget,
    window: PreviewWindow,
    resume: Resume | None,
) -> list[tuple[PathSlot, list[AudioItem], list[tuple[str, str]]]]:
    """The chain run (preview_run) and each card's outputs written as WAVs (the part heard): per card made,
    its key, its padded items and (labels text, file name) per output."""
    made = preview_run(project_folder, track_id, config, target, window, resume)
    result = []
    for (slot_id, stem), items in made:
        out_folder = _folder / _folder_name(track_id, slot_id, stem)
        shutil.rmtree(out_folder, ignore_errors=True)
        out_folder.mkdir(parents=True)
        files = []
        for i, item in enumerate(items):
            sf.write(out_folder / f"{i}.wav", window.crop(item.samples), item.sample_rate, subtype="FLOAT")
            files.append((", ".join(item.labels) or "result", f"{i}.wav"))
        result.append(((slot_id, stem), items, files))
    return result


async def calculate(
    project_folder: str, track_id: str, config: ChainConfig, slot_id: str, stem: str | None, center_sec: float
) -> None:
    """Calculate a card's preview (and those of the cards it goes through). Raises RuntimeError if another
    preview or a job is running."""
    global busy, _calculations
    if busy:
        raise RuntimeError("Another preview is being calculated")
    other = jobs.running_job()
    if other:
        raise RuntimeError(f'Previews are off while "{other.track_name}" is {other.doing_text}')
    busy = True
    try:
        config = copy.deepcopy(config)  # as it is now (the cards may change while it runs)
        window = await run.io_bound(preview_window, project_folder, track_id, center_sec)
        for key in [k for k in previews if k[0] != track_id]:  # one track's previews at a time
            del previews[key]

        # start from the closest card above whose result is up to date for this window
        resume = None
        for (path_slot, path_stem), slot_config in reversed(preview_path(config, slot_id, stem)[:-1]):
            kept = previews.get((track_id, path_slot, path_stem))
            if (
                kept is not None
                and is_running_slot(path_slot, slot_config)
                and kept.window == window
                and kept.signature == preview_signature(config, path_slot, path_stem)
            ):
                resume = Resume(path_slot, path_stem, kept.items)
                break

        made = await run.io_bound(_run, project_folder, track_id, config, PreviewTarget(slot_id, stem), window, resume)
    finally:
        busy = False
    _calculations += 1
    _windows[track_id] = window
    for (made_slot, made_stem), items, files in made:
        name = _folder_name(track_id, made_slot, made_stem)
        previews[(track_id, made_slot, made_stem)] = Preview(
            preview_signature(config, made_slot, made_stem),
            window,
            items,
            [(labels, f"/preview-audio/{name}/{file}?v={_calculations}") for labels, file in files],
        )
