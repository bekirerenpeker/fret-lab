"""Background jobs (processing a track, calculating its notes or rhythm) and model downloads. They don't belong
to a page: pages only watch them.

One job at a time, of any kind. A finished job stays in `jobs` (so pages can show its result)
until it's cleared or a new job starts on that track.
"""

import copy
from dataclasses import dataclass, field

from nicegui import app, background_tasks, run

from core.actions.notes import calculate_raw, update_notes
from core.actions.processing import process_track
from core.actions.rhythm import calculate_rhythm, copy_rhythm
from core.model_store import store
from core.model_store.catalog import CATALOG
from core.notes.note_models import NOTE_MODELS
from core.notes.raw import RawCancelled
from core.processing.models import ChainConfig
from core.processing.runner import ChainCancelled
from core.rhythm.beats import BeatsCancelled

RUNNING = "running"
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"

PROCESSING = "processing"  # job kinds
NOTES = "notes"
RHYTHM = "rhythm"

# per kind: (what the track is doing, for messages; the job's name, for status labels)
_KIND_TEXTS = {
    PROCESSING: ("being processed", "Processing"),
    NOTES: ("calculating notes", "Calculating notes"),
    RHYTHM: ("calculating rhythm", "Calculating rhythm"),
}


@dataclass
class Job:
    track_id: str
    track_name: str
    kind: str = PROCESSING
    state: str = RUNNING
    step_name: str = "Starting…"
    step_index: int = 0
    step_count: int = 0
    step_fraction: float = 0.0  # how far the current step is, 0..1 (only models report it)
    error: str | None = None
    new_track_names: list[str] = field(default_factory=list)
    copied_from: str | None = None  # rhythm jobs: name of the track the rhythm is copied from
    model_name: str | None = None  # notes jobs: the note model used
    cancel_requested: bool = False

    @property
    def progress(self) -> float:
        """Overall progress 0..1."""
        if not self.step_count:
            return 0.0
        return (max(0, self.step_index - 1) + self.step_fraction) / self.step_count

    @property
    def doing_text(self) -> str:
        """What the track is doing, for messages: "being processed" / "calculating notes" / ..."""
        return _KIND_TEXTS[self.kind][0]

    @property
    def name(self) -> str:
        """The job's name, for status labels: "Processing" / "Calculating notes" / ..."""
        return _KIND_TEXTS[self.kind][1]

    @property
    def step_text(self) -> str:
        return f"Step {self.step_index} of {self.step_count}" if self.step_count else "Loading audio…"

    @property
    def status_text(self) -> str:
        """Short status for labels (bound: it changes as the job goes): "Cancelling…" once a cancel was
        asked, "Loading the model…" until a notes / rhythm job reports progress, else its name."""
        if self.cancel_requested:
            return "Cancelling…"
        if self.kind == PROCESSING:
            return f"Processing {self.step_index}/{self.step_count}"
        if self.step_fraction == 0 and self.copied_from is None:  # every model reports progress once it runs
            return "Loading the model…"
        return f"{self.name}…"


jobs: dict[str, Job] = {}  # track_id -> its job

# bumped whenever a job starts, finishes or is cleared: pages poll it to know when to rebuild
version = 0


def _bump() -> None:
    global version
    version += 1


def cancel(item: "Job | Download") -> None:
    """Ask a job or a download to stop (it stops at its next check; labels show "Cancelling…" meanwhile)."""
    item.cancel_requested = True
    _bump()


def running_job() -> Job | None:
    return next((job for job in jobs.values() if job.state == RUNNING), None)


def is_running(track_id: str) -> bool:
    job = jobs.get(track_id)
    return job is not None and job.state == RUNNING


def job_of_kind(track_id: str, kind: str) -> Job | None:
    """The track's job if it is of that kind (a track has at most one job, of any kind)."""
    job = jobs.get(track_id)
    return job if job is not None and job.kind == kind else None


def _new_job(track_id: str, track_name: str, kind: str) -> Job:
    other = running_job()
    if other:
        raise RuntimeError(f'Wait: "{other.track_name}" is {other.doing_text}')
    job = Job(track_id, track_name, kind)
    jobs[track_id] = job
    _bump()
    return job


def start_processing(project_folder: str, track_id: str, track_name: str, config: ChainConfig) -> Job:
    job = _new_job(track_id, track_name, PROCESSING)
    # a copy: editing the settings meanwhile must not change the running chain
    background_tasks.create(_run_processing(job, project_folder, copy.deepcopy(config)))
    return job


def start_notes(
    project_folder: str, track_id: str, track_name: str, model_id: str, generation: dict | None = None
) -> Job:
    """Run a note model (NOTE_MODELS) on the track (notes/raw.npz) with these generation settings, then
    update its notes."""
    job = _new_job(track_id, track_name, NOTES)
    job.step_name, job.step_index, job.step_count = "Calculating notes", 1, 1
    job.model_name = NOTE_MODELS[model_id].name
    background_tasks.create(_run_notes(job, project_folder, model_id, copy.deepcopy(generation or {})))
    return job


def start_rhythm(
    project_folder: str, track_id: str, track_name: str, settings: dict, copy_from: tuple[str, str] | None = None
) -> Job:
    """Find the track's beats and bars with these settings, or copy them from copy_from = (track id, name)
    (calculated there first with these settings if it has no rhythm yet)."""
    job = _new_job(track_id, track_name, RHYTHM)
    job.step_name, job.step_index, job.step_count = "Calculating rhythm", 1, 1
    job.copied_from = copy_from[1] if copy_from else None
    background_tasks.create(
        _run_rhythm(job, project_folder, copy.deepcopy(settings), copy_from[0] if copy_from else None)
    )
    return job


def clear_job(track_id: str) -> None:
    """Forget a finished job (after its result was seen)."""
    job = jobs.get(track_id)
    if job and job.state != RUNNING:
        del jobs[track_id]
        _bump()


async def _run_processing(job: Job, project_folder: str, config: ChainConfig) -> None:
    def on_progress(name: str, index: int, count: int) -> None:
        job.step_name, job.step_index, job.step_count, job.step_fraction = name, index, count, 0.0

    def on_step_progress(fraction: float) -> None:
        job.step_fraction = fraction

    try:
        tracks = await run.io_bound(
            process_track,
            project_folder,
            job.track_id,
            config,
            on_progress=on_progress,
            should_cancel=lambda: job.cancel_requested,
            on_step_progress=on_step_progress,
        )
    except ChainCancelled:
        job.state = CANCELLED
    except Exception as e:
        job.state = FAILED
        job.error = str(e) or type(e).__name__
    else:
        job.new_track_names = [track.name for track in tracks]
        job.state = DONE
    _bump()


async def _run_notes(job: Job, project_folder: str, model_id: str, generation: dict) -> None:
    def on_progress(fraction: float) -> None:
        job.step_fraction = fraction

    def work() -> None:
        calculate_raw(
            project_folder,
            job.track_id,
            model_id,
            generation,
            on_progress=on_progress,
            should_cancel=lambda: job.cancel_requested,
        )
        update_notes(project_folder, job.track_id)

    try:
        await run.io_bound(work)
    except RawCancelled:
        job.state = CANCELLED
    except Exception as e:
        job.state = FAILED
        job.error = str(e) or type(e).__name__
    else:
        job.state = DONE
    _bump()


async def _run_rhythm(job: Job, project_folder: str, settings: dict, copy_from_id: str | None) -> None:
    def on_progress(fraction: float) -> None:
        job.step_fraction = fraction

    def should_cancel() -> bool:
        return job.cancel_requested

    def work() -> None:
        if copy_from_id is None:
            calculate_rhythm(project_folder, job.track_id, settings, on_progress=on_progress, should_cancel=should_cancel)
        else:
            copy_rhythm(
                project_folder, copy_from_id, job.track_id, settings, on_progress=on_progress, should_cancel=should_cancel
            )

    try:
        await run.io_bound(work)
    except BeatsCancelled:
        job.state = CANCELLED
    except Exception as e:
        job.state = FAILED
        job.error = str(e) or type(e).__name__
    else:
        job.state = DONE
    _bump()


# ----- model downloads (Models manager): next to the jobs, any number at once -----


@dataclass
class Download:
    model_id: str
    state: str = RUNNING  # RUNNING | FAILED (done / cancelled ones are removed)
    done: int = 0  # bytes
    total: int = 0  # bytes, 0 = not known yet
    error: str | None = None
    cancel_requested: bool = False


downloads: dict[str, Download] = {}  # model id -> its download


def start_download(model_id: str) -> Download:
    download = Download(model_id)
    downloads[model_id] = download
    _bump()
    background_tasks.create(_run_download(download))
    return download


def model_in_use() -> str | None:
    """Why models can't be deleted right now (a job might be using one), else None."""
    job = running_job()
    return f'Wait: "{job.track_name}" is {job.doing_text}' if job else None


async def _run_download(download: Download) -> None:
    def on_progress(done: int, total: int) -> None:
        download.done, download.total = done, total

    try:
        await run.io_bound(
            store.download, CATALOG[download.model_id], on_progress, lambda: download.cancel_requested
        )
    except store.DownloadCancelled:
        del downloads[download.model_id]
    except Exception as e:
        download.state = FAILED
        download.error = str(e) or type(e).__name__
    else:
        del downloads[download.model_id]
    _bump()


@app.on_startup
def _download_defaults() -> None:
    """The default models (Basic Pitch, Beat This!) are downloaded when the app starts without them (first start)."""
    for model_id in store.missing_defaults():
        if model_id not in downloads:
            start_download(model_id)


@app.on_shutdown
def _cancel_all() -> None:
    """Closing the app stops the running job soon after (processing: after its current step); nothing is written.
    Downloads stop too (their half files are removed)."""
    for job in jobs.values():
        job.cancel_requested = True
    for download in downloads.values():
        download.cancel_requested = True
