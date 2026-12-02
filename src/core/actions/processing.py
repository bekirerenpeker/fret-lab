import copy
import shutil
import uuid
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
from core.processing.models import MIX_STEM, AudioItem, ChainConfig, StepProgressFn
from core.processing.runner import CancelFn, PreviewTarget, ProgressFn, run_chain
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


def preview_track(
    project_folder: str,
    track_id: str,
    config: ChainConfig,
    target: PreviewTarget,
    center_sec: float,
    out_folder: Path,
) -> list[tuple[list[str], Path]]:
    """Run the chain up to `target` on 5 s around center_sec; write the outputs as WAVs.

    out_folder is emptied first. Returns (labels, wav file) per output.
    The clip step is skipped: center_sec is a time in the full track (the player's playhead).
    """
    config = copy.deepcopy(config)
    if "clip" in config.slots:
        config.slots["clip"].enabled = False
    parent = load_track_metadata(project_folder, track_id)
    audio_file = get_track_audio_file(project_folder, parent)
    info = sf.info(audio_file)
    duration = info.frames / info.samplerate

    # the 5 s window, shifted to stay inside the track; then the padded part to process
    start = min(max(0.0, center_sec - PREVIEW_LENGTH_SEC / 2), max(0.0, duration - PREVIEW_LENGTH_SEC))
    end = min(duration, start + PREVIEW_LENGTH_SEC)
    read_start = max(0.0, start - PREVIEW_PADDING_SEC)
    read_end = min(duration, end + PREVIEW_PADDING_SEC)
    samples, sample_rate = sf.read(
        audio_file,
        dtype="float32",
        always_2d=True,
        start=round(read_start * info.samplerate),
        stop=round(read_end * info.samplerate),
    )

    groups = run_chain(samples, sample_rate, config, target=target)

    crop_from = round((start - read_start) * PROCESSING_SAMPLE_RATE)
    crop_to = crop_from + round((end - start) * PROCESSING_SAMPLE_RATE)
    shutil.rmtree(out_folder, ignore_errors=True)
    out_folder.mkdir(parents=True)
    results = []
    for items in groups.values():
        for item in items:
            wav = out_folder / f"{len(results)}.wav"
            sf.write(wav, item.samples[crop_from:crop_to], item.sample_rate, subtype="FLOAT")
            results.append((item.labels, wav))
    return results
