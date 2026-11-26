"""Background processing jobs. They don't belong to a page: pages only watch them.

One job at a time. A finished job stays in `jobs` (so pages can show its result)
until it's cleared or a new job starts on that track.
"""

import copy
from dataclasses import dataclass, field

from nicegui import app, background_tasks, run

from core.actions.processing import process_track
from core.processing.models import ChainConfig
from core.processing.runner import ChainCancelled

RUNNING = "running"
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"


@dataclass
class Job:
    track_id: str
    track_name: str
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


def start_job(project_folder: str, track_id: str, track_name: str, config: ChainConfig) -> Job:
    if running_job():
        raise RuntimeError("Another track is already being processed")
    job = Job(track_id, track_name)
    jobs[track_id] = job
    _bump()
    # a copy: editing the settings meanwhile must not change the running chain
    background_tasks.create(_run(job, project_folder, copy.deepcopy(config)))
    return job


def clear_job(track_id: str) -> None:
    """Forget a finished job (after its result was seen)."""
    job = jobs.get(track_id)
    if job and job.state != RUNNING:
        del jobs[track_id]
        _bump()


async def _run(job: Job, project_folder: str, config: ChainConfig) -> None:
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


@app.on_shutdown
def _cancel_all() -> None:
    """Closing the app stops the job after its current step; nothing is written."""
    for job in jobs.values():
        job.cancel_requested = True
