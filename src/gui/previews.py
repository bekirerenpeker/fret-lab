"""Preview calculation: one at a time, results kept per card so page rebuilds don't lose them.

Preview WAVs live in a temp folder for the session (overwritten per card, removed on exit).
"""

import atexit
import copy
import shutil
import tempfile
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import app, run

from core.actions.processing import preview_track
from core.processing.models import ChainConfig
from core.processing.runner import PreviewTarget
from gui import jobs

_folder = Path(tempfile.mkdtemp(prefix="fretlab-previews-"))
atexit.register(shutil.rmtree, _folder, True)

PreviewKey = tuple[str, str, str | None]  # (track id, slot id, stem or None)
PreviewOutput = tuple[str, str]  # (labels text for the tooltip, url)

results: dict[PreviewKey, list[PreviewOutput]] = {}
busy = False
_calculations = 0  # part of every url, so the browser never plays an old cached file


@app.get("/preview-audio/{name}/{file}")
def _preview_audio(name: str, file: str) -> FileResponse:
    path = (_folder / name / file).resolve()
    if path.parent.parent != _folder.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="Preview not found")
    return FileResponse(path, media_type="audio/wav")


async def calculate(
    project_folder: str, track_id: str, config: ChainConfig, slot_id: str, stem: str | None, center_sec: float
) -> list[PreviewOutput]:
    """Raises RuntimeError if another preview or a job is running."""
    global busy, _calculations
    if busy:
        raise RuntimeError("Another preview is being calculated")
    other = jobs.running_job()
    if other:
        raise RuntimeError(f'Previews are off while "{other.track_name}" is {other.doing_text}')
    busy = True
    name = f"{track_id}_{slot_id}_{stem or 'all'}"
    try:
        outputs = await run.io_bound(
            preview_track,
            project_folder,
            track_id,
            copy.deepcopy(config),
            PreviewTarget(slot_id, stem),
            center_sec,
            _folder / name,
        )
    finally:
        busy = False
    _calculations += 1
    results[(track_id, slot_id, stem)] = [
        (", ".join(labels) or "result", f"/preview-audio/{name}/{wav.name}?v={_calculations}")
        for labels, wav in outputs
    ]
    return results[(track_id, slot_id, stem)]
