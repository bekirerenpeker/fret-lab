import copy
import hashlib
import shutil
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import orjson
import soundfile as sf

from core.actions.region import clip_regions
from core.actions.track import (
    get_track_audio_file,
    get_track_folder,
    load_track_metadata,
    next_track_order,
    save_track_metadata,
)
from core.constants import (
    PROCESSING_SAMPLE_RATE,
    TRACK_AUDIO_FILENAME,
    TRACK_PROCESSING_FILENAME,
    TRACK_REGIONS_FILENAME,
)
from core.models.region import Region
from core.models.track import Track, TrackAudio, TrackSource
from core.processing.models import MIX_STEM, PER_STEM, AudioItem, ChainConfig, SlotConfig, StepProgressFn
from core.processing.registry import SLOTS, SLOTS_BY_ID
from core.processing.runner import CancelFn, PreviewTarget, ProgressFn, Resume, run_chain
from core.processing.steps.clip import ClipSettings, clip_window
from core.serialize import class_from_dict, dict_from_class


def load_chain(project_folder: str, track_id: str) -> ChainConfig:
    """The track's saved chain (processing.json), or an empty one (everything disabled)."""
    chain_file = get_track_folder(project_folder, track_id) / TRACK_PROCESSING_FILENAME
    if not chain_file.is_file():
        return ChainConfig()
    return class_from_dict(ChainConfig, orjson.loads(chain_file.read_bytes()))


def save_chain(project_folder: str, track_id: str, config: ChainConfig) -> None:
    chain_file = get_track_folder(project_folder, track_id) / TRACK_PROCESSING_FILENAME
    chain_file.write_bytes(orjson.dumps(config, option=orjson.OPT_INDENT_2))


def processed_track_name(parent_name: str, labels: list[str]) -> str:
    """Name of a result track: parent name + labels, e.g. "Asturias Guitar, left, guitar"."""
    return ", ".join([parent_name, *labels])


def _clip_start(config: ChainConfig) -> float | None:
    """Where the clip step starts (seconds in the parent), or None if clip is off."""
    slot_config = config.slots.get("clip")
    if slot_config is None or not slot_config.enabled:
        return None
    start, _ = clip_window(class_from_dict(ClipSettings, slot_config.settings.get("clip", {})))
    return start


def _write_result_track(
    project_folder: str,
    parent: Track,
    item: AudioItem,
    stem: str | None,
    config: ChainConfig,
    clip_start: float | None,
) -> Track:
    track_id = str(uuid.uuid4())
    track_folder = get_track_folder(project_folder, track_id)
    track_folder.mkdir()
    try:
        samples = item.samples
        peak = float(np.abs(samples).max(initial=0))
        if peak > 1:  # 16-bit can't hold more than full scale: scale down instead of clipping
            samples = samples / peak
        sf.write(track_folder / TRACK_AUDIO_FILENAME, samples, item.sample_rate, subtype="PCM_16")

        parent_regions = get_track_folder(project_folder, parent.guid) / TRACK_REGIONS_FILENAME
        if parent_regions.is_file() and clip_start is None:  # same timing, so the parent's regions still fit
            shutil.copyfile(parent_regions, track_folder / TRACK_REGIONS_FILENAME)
        elif parent_regions.is_file():  # clipped: shift and trim them to the new timing
            regions = [class_from_dict(Region, r) for r in orjson.loads(parent_regions.read_bytes())]
            regions = clip_regions(regions, clip_start, len(samples) / item.sample_rate)
            (track_folder / TRACK_REGIONS_FILENAME).write_bytes(orjson.dumps(regions, option=orjson.OPT_INDENT_2))

        track = Track(
            guid=track_id,
            name=processed_track_name(parent.name, item.labels),
            created_at=datetime.now(UTC).isoformat(),
            source=TrackSource(
                type="separated" if stem else "processed",
                original={
                    "parent": parent.guid,
                    "stem": stem,
                    "labels": item.labels,
                    "chain": dict_from_class(config),
                },
            ),
            audio=TrackAudio(
                file=TRACK_AUDIO_FILENAME,
                sample_rate=item.sample_rate,
                channels=samples.shape[1],
                duration_sec=len(samples) / item.sample_rate,
            ),
            order=next_track_order(project_folder),
        )
        save_track_metadata(project_folder, track)
    except Exception:
        shutil.rmtree(track_folder, ignore_errors=True)
        raise
    return track


def process_track(
    project_folder: str,
    track_id: str,
    config: ChainConfig,
    *,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
    on_step_progress: StepProgressFn | None = None,
) -> list[Track]:
    """Run the chain on a track and save every result as a new track.

    Nothing is written unless the whole run succeeds (a failure or cancel leaves no tracks behind).
    Raises ChainCancelled if cancelled.
    """
    parent = load_track_metadata(project_folder, track_id)
    samples, sample_rate = sf.read(get_track_audio_file(project_folder, parent), dtype="float32", always_2d=True)
    groups = run_chain(
        samples,
        sample_rate,
        config,
        on_progress=on_progress,
        should_cancel=should_cancel,
        on_step_progress=on_step_progress,
    )

    separated = list(groups) != [MIX_STEM]
    clip_start = _clip_start(config)
    created: list[Track] = []
    try:
        for stem, items in groups.items():
            for item in items:
                created.append(
                    _write_result_track(
                        project_folder, parent, item, stem if separated else None, config, clip_start
                    )
                )
    except Exception:
        for track in created:  # all or nothing
            shutil.rmtree(get_track_folder(project_folder, track.guid), ignore_errors=True)
        raise
    return created


PREVIEW_LENGTH_SEC = 5.0
PREVIEW_PADDING_SEC = 3.0  # extra audio on each side while processing (models need context), cut off after
PREVIEW_SKIPPED_SLOT = "clip"  # previews take their window from the full track


@dataclass(frozen=True)
class PreviewWindow:
    """The part of the track a preview is made of: start..end is heard, read_start..read_end is processed
    (padding on both sides, for the models' context). audio: the track's audio file (mtime:size)."""

    start: float
    end: float
    read_start: float
    read_end: float
    audio: str

    def crop(self, samples: np.ndarray) -> np.ndarray:
        """A processed (padded) result cut down to the part heard."""
        crop_from = round((self.start - self.read_start) * PROCESSING_SAMPLE_RATE)
        return samples[crop_from : crop_from + round((self.end - self.start) * PROCESSING_SAMPLE_RATE)]


def preview_window(project_folder: str, track_id: str, center_sec: float) -> PreviewWindow:
    """The 5 s around center_sec (the player's playhead), shifted to stay inside the track, with its padding."""
    audio_file = get_track_audio_file(project_folder, load_track_metadata(project_folder, track_id))
    info = sf.info(audio_file)
    duration = info.frames / info.samplerate
    start = min(max(0.0, center_sec - PREVIEW_LENGTH_SEC / 2), max(0.0, duration - PREVIEW_LENGTH_SEC))
    end = min(duration, start + PREVIEW_LENGTH_SEC)
    stat = audio_file.stat()
    return PreviewWindow(
        round(start, 4),
        round(end, 4),
        round(max(0.0, start - PREVIEW_PADDING_SEC), 4),
        round(min(duration, end + PREVIEW_PADDING_SEC), 4),
        f"{stat.st_mtime_ns}:{stat.st_size}",
    )


PathSlot = tuple[str, str | None]  # (slot id, stem tab or None before / at separation)


def preview_path(config: ChainConfig, slot_id: str, stem: str | None) -> list[tuple[PathSlot, SlotConfig]]:
    """Every card a preview of this card goes through, in order, itself last, with its config (switched off
    ones too). The clip card is left out: previews skip it."""
    path = []
    for slot in SLOTS:
        if slot.id == PREVIEW_SKIPPED_SLOT:
            pass
        elif slot.section == PER_STEM:
            if stem is not None:
                path.append(((slot.id, stem), config.stems.get(stem, {}).get(slot.id, SlotConfig())))
        else:
            path.append(((slot.id, None), config.slots.get(slot.id, SlotConfig())))
        if slot.id == slot_id:
            break
    return path


def preview_signature(config: ChainConfig, slot_id: str, stem: str | None) -> str:
    """A hash of the settings of this card and of every card above it on its way: changes when any of them
    changes (so a card's settings change makes it and everything below it out of date)."""
    path = [[slot_id_, stem_, dict_from_class(c)] for (slot_id_, stem_), c in preview_path(config, slot_id, stem)]
    return hashlib.sha256(orjson.dumps(path, option=orjson.OPT_SORT_KEYS)).hexdigest()


def is_running_slot(slot_id: str, slot_config: SlotConfig) -> bool:
    """The card is switched on and has a step to run."""
    return slot_config.enabled and SLOTS_BY_ID[slot_id].option(slot_config.choice) is not None


def preview_run(
    project_folder: str,
    track_id: str,
    config: ChainConfig,
    target: PreviewTarget,
    window: PreviewWindow,
    resume: Resume | None = None,
) -> list[tuple[PathSlot, list[AudioItem]]]:
    """Run the chain up to target on the window's (padded) audio, or from resume (a result kept from before,
    of a card on the way). Returns every card's result made on the way, the target's last (still padded:
    PreviewWindow.crop for the part heard). The clip card is skipped: the window is in the full track."""
    config = copy.deepcopy(config)
    if PREVIEW_SKIPPED_SLOT in config.slots:
        config.slots[PREVIEW_SKIPPED_SLOT].enabled = False
    samples, sample_rate = None, PROCESSING_SAMPLE_RATE
    if resume is None:
        audio_file = get_track_audio_file(project_folder, load_track_metadata(project_folder, track_id))
        info = sf.info(audio_file)
        samples, sample_rate = sf.read(
            audio_file,
            dtype="float32",
            always_2d=True,
            start=round(window.read_start * info.samplerate),
            stop=round(window.read_end * info.samplerate),
        )
    made: list[tuple[PathSlot, list[AudioItem]]] = []
    run_chain(
        samples,
        sample_rate,
        config,
        target=target,
        resume=resume,
        on_slot_done=lambda slot_id, stem, items: made.append(((slot_id, stem), items)),
    )
    return made
