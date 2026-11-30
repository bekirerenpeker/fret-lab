"""MuScriptor (Kyutai & Mirelo, 2026; code MIT, weights CC BY-NC 4.0, gated on Hugging Face): multi-instrument
transcription of full mixes, through the muscriptor package. Saved as a note list (note_list.py).

The weights come from the Models manager (models/muscriptor/<size>/, with its config.json next to them),
never from the package's own download. It works through 5 s chunks and reports each one, so there is
progress, and cancelling just stops reading its stream. It gives no loudness: every note gets 1.
"""

import numpy as np
import torch

from core.audio import resample
from core.constants import MODELS_FOLDER
from core.model_store.catalog import MUSCRIPTOR
from core.model_store.store import is_installed, missing_message
from core.notes.instruments import DRUMS
from core.notes.note_list import NoteListRaw, from_notes
from core.notes.raw import CancelFn, ProgressFn, RawCancelled
from core.notes.settings import MUSCRIPTOR_EXPECT, MuscriptorGenerationSettings

SAMPLE_RATE = 16000

_loaded: dict = {"size": None, "model": None}


def weights_file(size: str):
    return MODELS_FOLDER / "muscriptor" / size / "model.safetensors"


def _name(group: str) -> str:
    """Its instrument group -> our instrument name: "clean_electric_guitar" -> "Clean electric guitar"."""
    if group == "drums":
        return DRUMS
    if group == "soprano_and_alto_sax":
        return "Soprano & alto sax"
    return group.replace("_", " ").capitalize()


def _model(size: str):
    from muscriptor import TranscriptionModel  # heavy import: only when running it

    if _loaded["size"] != size:
        _loaded.update(size=None, model=None)  # free the other size first
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        _loaded.update(size=size, model=TranscriptionModel.load_model(weights_path=weights_file(size)))
    return _loaded["model"]


def compute_muscriptor_raw(
    samples: np.ndarray,
    sample_rate: int,
    *,
    settings: MuscriptorGenerationSettings,
    on_progress: ProgressFn | None = None,
    should_cancel: CancelFn | None = None,
) -> NoteListRaw:
    from muscriptor import NoteEndEvent, NoteStartEvent
    from muscriptor.events import ProgressEvent

    if not is_installed(MUSCRIPTOR[settings.size]):
        raise RuntimeError(missing_message(MUSCRIPTOR[settings.size]) + " (or pick an installed size)")
    audio = resample(samples, sample_rate, SAMPLE_RATE).mean(axis=1).astype(np.float32)
    duration = len(audio) / SAMPLE_RATE
    model = _model(settings.size)

    starts: dict[int, NoteStartEvent] = {}
    notes: list[tuple[float, float, int, float, str]] = []
    events = model.transcribe((torch.from_numpy(audio)[None], SAMPLE_RATE), instruments=MUSCRIPTOR_EXPECT[settings.instruments])
    try:
        for event in events:
            if should_cancel and should_cancel():
                raise RawCancelled()
            if isinstance(event, NoteStartEvent):
                starts[event.index] = event
            elif isinstance(event, NoteEndEvent):
                start = starts.pop(event.start_event.index, event.start_event)
                notes.append((start.start_time, event.end_time, start.pitch, 1.0, _name(start.instrument)))
            elif isinstance(event, ProgressEvent) and on_progress and event.total:
                on_progress(event.completed / event.total)
    finally:
        events.close()  # stops the model if we left early
    for start in starts.values():  # never ended: runs to the end of the track
        notes.append((start.start_time, duration, start.pitch, 1.0, _name(start.instrument)))
    return from_notes(notes)
