from nicegui import ui

from core.actions.region import get_regions
from core.models.track import Track
from gui import state
from gui.pages.track.components.audio_tab.audio_view import AudioView
from gui.pages.track.components.audio_tab.channel_lane import ChannelLane
from gui.pages.track.components.audio_tab.regions_sidebar import RegionsSidebar


def audio_tab(track: Track) -> None:
    assert state.project_folder is not None
    regions = get_regions(track, state.project_folder)
    with ui.row().classes("w-full no-wrap items-start gap-4"):
        # the AudioView adds the play button and time slider below the lanes itself
        with (
            AudioView(track, regions=regions).classes("flex-1 min-w-0") as view,
            ui.column().classes("w-full gap-2"),
        ):
            for channel in range(track.audio.channels):  # mono: 1 lane, stereo: 2
                ChannelLane(track, channel, on_mute_change=view.set_muted)
        RegionsSidebar(
            track, regions, on_change=view.set_regions, get_time=view.get_time
        )
