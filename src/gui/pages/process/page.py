from collections.abc import Callable

from nicegui import ui

from core.actions.processing import load_chain, save_chain
from core.actions.track import load_track_metadata, track_exists
from core.models.track import Track
from core.processing.models import BEFORE, SEPARATION, ChainConfig, SlotConfig
from core.processing.registry import SLOTS
from gui import jobs, state, theme
from gui.pages.process.components.preview_row import PreviewContext, PreviewPlayer, refresh_preview_rows
from gui.pages.process.components.process_header import process_header
from gui.pages.process.components.run_bar import run_bar
from gui.pages.process.components.running_view import result_view, running_view
from gui.pages.process.components.step_card import StepCard
from gui.pages.process.components.stem_tabs import StemTabs
from gui.pages.track.components.audio_tab.audio_view import AudioView
from gui.pages.track.components.audio_tab.channel_lane import ChannelLane


def _section_title(text: str) -> None:
    ui.label(text).classes("text-xl font-bold mt-4")


def _player(track: Track) -> AudioView:
    """The track's waveform + play / pause: its playhead is where previews are taken from."""
    with AudioView(track).classes("w-full") as view, ui.column().classes("w-full gap-2"):
        for channel in range(track.audio.channels):
            ChannelLane(track, channel, height=80, on_mute_change=view.set_muted)
    return view


def _chain_cards(
    project_folder: str,
    track_id: str,
    config: ChainConfig,
    preview_for: Callable[[str | None], PreviewContext],
) -> None:
    def save() -> None:
        save_chain(project_folder, track_id, config)
        refresh_preview_rows()  # previews of this card and the ones below it may be out of date now

    def separation_changed() -> None:
        save()
        stem_tabs.update_stems()

    with ui.column().classes("w-full max-w-4xl mx-auto gap-4"):
        _section_title("Before separation")
        for slot in SLOTS:
            if slot.section == BEFORE:
                StepCard(slot, config.slots.setdefault(slot.id, SlotConfig()), save, preview_for(None))

        _section_title("Separation")
        for slot in SLOTS:
            if slot.section == SEPARATION:
                StepCard(
                    slot,
                    config.slots.setdefault(slot.id, SlotConfig()),
                    separation_changed,
                    preview_for(None),
                )

        _section_title("Per stem")
        stem_tabs = StemTabs(config, save, preview_for)


@ui.page("/track/{track_id}/process")
def process_page(track_id: str) -> None:
    theme.setup()
    if state.project_folder is None or not track_exists(state.project_folder, track_id):
        ui.navigate.to("/")
        return
    project_folder = state.project_folder

    track = load_track_metadata(project_folder, track_id)
    config = load_chain(project_folder, track_id)

    def run_clicked() -> None:
        try:
            jobs.start_processing(project_folder, track_id, track.name, config)
        except RuntimeError as e:
            ui.notify(str(e), type="warning")
        content.refresh()

    seen_version = jobs.version

    @ui.refreshable
    def content() -> None:
        nonlocal seen_version
        seen_version = jobs.version
        job = jobs.job_of_kind(track_id, jobs.PROCESSING)  # a notes job of this track isn't shown here
        if job and job.state == jobs.RUNNING:
            running_view(job)
        elif job:
            result_view(job, on_back=content.refresh)
        else:
            _chain_cards(project_folder, track_id, config, preview_for)
            run_bar(run_clicked)

    def watch_jobs() -> None:
        # a job started / finished somewhere: rebuild (switches view, enables / disables Run)
        if jobs.version != seen_version:
            content.refresh()

    process_header(track)
    ui.separator()
    view = _player(track)
    player = PreviewPlayer()

    def preview_for(stem: str | None) -> PreviewContext:
        return PreviewContext(project_folder, track_id, config, stem, view.get_time, player)

    content()
    ui.timer(0.5, watch_jobs)
