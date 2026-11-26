"""Background jobs (processing a track, calculating its notes). They don't belong to a page: pages only watch them.

One job at a time, of any kind. A finished job stays in `jobs` (so pages can show its result)
until it's cleared or a new job starts on that track.
"""

import copy
from dataclasses import dataclass, field

from nicegui import app, background_tasks, run

from core.actions.notes import calculate_raw, update_notes
from core.actions.processing import process_track
from core.notes.raw import RawCancelled
from core.processing.models import ChainConfig
from core.processing.runner import ChainCancelled

RUNNING = "running"
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"

PROCESSING = "processing"  # job kinds
NOTES = "notes"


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
    cancel_requested: bool = False

    @property
    def progress(self) -> float:
        """Overall progress 0..1."""
        if not self.step_count:
            return 0.0
        return (max(0, self.step_index - 1) + self.step_fraction) / self.step_count

    @property
    def doing_text(self) -> str:
        """What the job does, for messages: "being processed" / "calculating notes"."""
        return "being processed" if self.kind == PROCESSING else "calculating notes"

    @property
    def step_text(self) -> str:
        return f"Step {self.step_index} of {self.step_count}" if self.step_count else "Loading audio…"


jobs: dict[str, Job] = {}  # track_id -> its job

# bumped whenever a job starts, finishes or is cleared: pages poll it to know when to rebuild
version = 0


def _bump() -> None:
    global version
    version += 1


def running_job() -> Job | None:
    return next((job for job in jobs.values() if job.state == RUNNING), None)


def is_running(track_id: str) -> bool:
    job = jobs.get(track_id)
    return job is not None and job.state == RUNNING


def job_of_kind(track_id: str, kind: str) -> Job | None:
    """The track's job if it is of that kind (a track has at most one job, of either kind)."""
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


def start_notes(project_folder: str, track_id: str, track_name: str) -> Job:
    """Run the transcription model on the track (notes/raw.npz), then update its notes."""
    job = _new_job(track_id, track_name, NOTES)
    job.step_name, job.step_index, job.step_count = "Calculating notes", 1, 1
    background_tasks.create(_run_notes(job, project_folder))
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


async def _run_notes(job: Job, project_folder: str) -> None:
    def on_progress(fraction: float) -> None:
        job.step_fraction = fraction

    def work() -> None:
        calculate_raw(
            project_folder, job.track_id, on_progress=on_progress, should_cancel=lambda: job.cancel_requested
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


@app.on_shutdown
def _cancel_all() -> None:
    """Closing the app stops the running job soon after (processing: after its current step); nothing is written."""
    for job in jobs.values():
        job.cancel_requested = True
