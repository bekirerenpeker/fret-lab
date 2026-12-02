"""Where each part's results live (tracks/<id>/parts/<part id>/), and what they are made from.

Every part (see core/quantize/parts) has its own sheet music, fretting and tab, in its own folder. Results
from before there were parts (at the track's root) are moved into parts/all/ the first time they are looked
for. Results of parts that no longer exist (the split changed) are removed when the next calculation runs.
"""

import hashlib
import re
import shutil
from collections.abc import Callable
from pathlib import Path

import orjson

from core.actions.quantize import load_part, load_quantized, refresh_quantized
from core.actions.track import get_track_folder
from core.constants import (
    TRACK_FRETTING_FILENAME,
    TRACK_PARTS_FOLDER_NAME,
    TRACK_SHEET_MUSIC_FILENAME,
    TRACK_SHEET_MUSIC_SETTINGS_FILENAME,
    TRACK_TAB_FILENAME,
    TRACK_TAB_SETTINGS_FILENAME,
)
from core.models.quantized import ALL_PART, QuantizedPart
from core.serialize import dict_from_class

_RESULT_FILES = [
    TRACK_SHEET_MUSIC_FILENAME,
    TRACK_SHEET_MUSIC_SETTINGS_FILENAME,
    TRACK_FRETTING_FILENAME,
    TRACK_TAB_FILENAME,
    TRACK_TAB_SETTINGS_FILENAME,
]
_PART_ID = re.compile(r"[a-z0-9_]+")


def _move_old_results(track_folder: Path) -> None:
    """Results saved at the track's root (before there were parts) -> parts/all/."""
    for name in _RESULT_FILES:
        old = track_folder / name
        if old.is_file():
            target = track_folder / TRACK_PARTS_FOLDER_NAME / ALL_PART
            target.mkdir(parents=True, exist_ok=True)
            old.replace(target / name)


def part_folder(project_folder: str, track_id: str, part_id: str) -> Path:
    """tracks/<id>/parts/<part id>/ (created)."""
    if not _PART_ID.fullmatch(part_id):
        raise ValueError(f"Not a part: {part_id!r}")
    track_folder = get_track_folder(project_folder, track_id)
    _move_old_results(track_folder)
    folder = track_folder / TRACK_PARTS_FOLDER_NAME / part_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def enabled_parts(project_folder: str, track_id: str) -> list[QuantizedPart]:
    """The parts switched on, in order ([] without quantized notes)."""
    quantized = load_quantized(project_folder, track_id)
    return [] if quantized is None else [p for p in quantized.parts if p.enabled]


def part_hash(project_folder: str, track_id: str, part_id: str) -> str:
    """A hash of one part's notes + the bars, for the fingerprints: changes in other parts don't touch it."""
    part = load_part(project_folder, track_id, part_id)
    if part is None:
        return "missing"
    return hashlib.sha256(orjson.dumps(dict_from_class(part))).hexdigest()


def remove_gone_parts(project_folder: str, track_id: str) -> None:
    """Delete the results of parts the track no longer has."""
    quantized = load_quantized(project_folder, track_id)
    if quantized is None:
        return
    track_folder = get_track_folder(project_folder, track_id)
    _move_old_results(track_folder)
    ids = {p.id for p in quantized.parts}
    folder = track_folder / TRACK_PARTS_FOLDER_NAME
    if folder.is_dir():
        for sub in folder.iterdir():
            if sub.is_dir() and sub.name not in ids:
                shutil.rmtree(sub, ignore_errors=True)


def for_enabled_parts(project_folder: str, track_id: str, action: Callable[[str], object]) -> tuple[int, list[str]]:
    """Run action(part_id) for every enabled part, one after the other; one failing doesn't stop the others.
    Returns (how many worked, the errors as "<part name>: <error>"). Brings the quantized notes up to date and
    removes results of parts gone first."""
    refresh_quantized(project_folder, track_id)
    remove_gone_parts(project_folder, track_id)
    parts = enabled_parts(project_folder, track_id)
    if not parts:
        return 0, ["Every part is switched off (Quantized tab)"]
    done = 0
    errors: list[str] = []
    for part in parts:
        try:
            action(part.id)
            done += 1
        except Exception as e:
            message = str(e) or type(e).__name__
            errors.append(f"{part.name}: {message}" if len(parts) > 1 else message)
    return done, errors
