import colorsys
import dataclasses
import random
import uuid
from pathlib import Path

import orjson

from core.actions.track import get_track_folder, load_track_metadata
from core.constants import TRACK_REGIONS_FILENAME
from core.models.region import Region
from core.models.track import Track
from core.serialize import class_from_dict

# regions.json holds a list of regions, topmost priority first (index 0 wins).
# By convention the last one is the base region spanning the whole track
# (not enforced here: the UI takes care of it).

BASE_REGION_NAME = "Base"
BASE_REGION_COLOR = "#9e9e9e"
NEW_REGION_NAME = "New region"


def _regions_file(track: Track, project_folder: str) -> Path:
    """<project_folder>/tracks/<track.guid>/regions.json"""
    return get_track_folder(project_folder, track.guid) / TRACK_REGIONS_FILENAME


# Distinct, clearly visible colors for new regions (Material Design 600 shades)
REGION_COLORS = (
    "#e53935",  # red
    "#1e88e5",  # blue
    "#43a047",  # green
    "#fb8c00",  # orange
    "#8e24aa",  # purple
    "#00897b",  # teal
    "#d81b60",  # pink
    "#3949ab",  # indigo
    "#fdd835",  # yellow
    "#00acc1",  # cyan
    "#7cb342",  # light green
    "#6d4c41",  # brown
)


def _pick_color(used: set[str]) -> str:
    """A random color from REGION_COLORS that no region uses yet.

    If all of them are taken: a random hue with the same saturation/lightness feel.
    """
    free = [c for c in REGION_COLORS if c not in used]
    if free:
        return random.choice(free)
    r, g, b = colorsys.hls_to_rgb(random.random(), 0.5, 0.7)
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


def _base_region(track: Track) -> Region:
    return Region(
        guid=str(uuid.uuid4()),
        name=BASE_REGION_NAME,
        color=BASE_REGION_COLOR,
        start_sec=0.0,
        end_sec=track.audio.duration_sec,
    )


def save_regions(track: Track, project_folder: str, regions: list[Region]) -> None:
    """Write the regions (topmost priority first) to the track's regions.json."""
    _regions_file(track, project_folder).write_bytes(
        orjson.dumps(regions, option=orjson.OPT_INDENT_2)
    )


def get_regions(track: Track, project_folder: str) -> list[Region]:
    """The track's regions, topmost priority at index 0.

    If the track has no regions.json yet, it is created with just the base region.
    """
    regions_file = _regions_file(track, project_folder)
    if not regions_file.exists():
        regions = [_base_region(track)]
        save_regions(track, project_folder, regions)
        return regions
    return [class_from_dict(Region, r) for r in orjson.loads(regions_file.read_bytes())]


def set_region_settings(project_folder: str, track_id: str, region_guid: str, key: str, settings: dict) -> None:
    """Save one section of a region's settings (e.g. key "notes") to regions.json.

    Read fresh, so other changes are kept. {} = that section back to its defaults.
    """
    track = load_track_metadata(project_folder, track_id)
    regions = get_regions(track, project_folder)
    for region in regions:
        if region.guid == region_guid:
            region.settings[key] = settings
            save_regions(track, project_folder, regions)
            return
    raise ValueError("The region no longer exists")


def create_new_region(track: Track, project_folder: str) -> Region:
    """Add a region named "New region" on top (highest priority).

    Its color is one of REGION_COLORS that no other region of the track uses yet.
    It spans the whole track; its start/end are meant to be adjusted afterwards.
    """
    regions = get_regions(track, project_folder)
    region = Region(
        guid=str(uuid.uuid4()),
        name=NEW_REGION_NAME,
        color=_pick_color({r.color.lower() for r in regions}),
        start_sec=0.0,
        end_sec=track.audio.duration_sec,
    )
    regions.insert(0, region)
    save_regions(track, project_folder, regions)
    return region


def flatten_regions(regions: list[Region]) -> list[tuple[float, float, Region]]:
    """Which region wins where: non-overlapping (start, end, region) pieces, in time order.

    regions must be topmost first. At every moment only the topmost region covering it
    is kept, so overlapping regions never mix. Gaps covered by no region are left out.
    A region whose start is after its end covers nothing (it is skipped).
    """
    # every place where some region starts or ends; between two of them nothing changes
    bounds = sorted({t for r in regions for t in (r.start_sec, r.end_sec)})
    pieces: list[tuple[float, float, Region]] = []
    for start, end in zip(bounds, bounds[1:]):
        middle = (start + end) / 2
        winner = next(
            (r for r in regions if r.start_sec <= middle < r.end_sec), None
        )  # first match = topmost
        if winner is None:
            continue
        if pieces and pieces[-1][2] is winner and pieces[-1][1] == start:
            pieces[-1] = (pieces[-1][0], end, winner)  # same region continues: extend
        else:
            pieces.append((start, end, winner))
    return pieces


def clip_regions(regions: list[Region], start_sec: float, duration_sec: float) -> list[Region]:
    """Regions for audio that was cut to start_sec .. start_sec + duration_sec.

    Every region is shifted by -start_sec and trimmed to the new length; regions that end up
    completely outside are dropped. The last one (the base region) is set to cover the whole new length.
    """
    if not regions:
        return []
    *others, base = regions
    result = []
    for region in others:
        start, end = region.start_sec - start_sec, region.end_sec - start_sec
        if (start <= 0 and end <= 0) or (start >= duration_sec and end >= duration_sec):
            continue  # completely outside the clip
        result.append(
            dataclasses.replace(
                region,
                start_sec=min(max(start, 0.0), duration_sec),
                end_sec=min(max(end, 0.0), duration_sec),
            )
        )
    result.append(dataclasses.replace(base, start_sec=0.0, end_sec=duration_sec))
    return result
