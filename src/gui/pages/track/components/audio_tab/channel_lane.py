from collections.abc import Callable

from nicegui import ui

from core.models.track import Track
from gui.pages.track.components.audio_tab.waveform import Waveform


class ChannelLane(ui.row):
    """One channel: a mute toggle on the left, the waveform next to it.

    on_mute_change(channel, muted) is called whenever the mute state changes
    (the audio tab passes AudioView.set_muted here, so playback follows it).
    """

    def __init__(
        self,
        track: Track,
        channel: int,
        height: int = 120,
        on_mute_change: Callable[[int, bool], object] | None = None,
    ) -> None:
        super().__init__()
        self.classes("w-full items-center no-wrap gap-2")
        self.channel = channel
        self.muted = False
        self._on_mute_change = on_mute_change
        with self:
            self._mute_button = ui.button(
                icon="volume_up", on_click=self.toggle_mute
            ).props("flat round dense")
            self.waveform = Waveform(track, channel, height=height).classes("flex-1")

    def toggle_mute(self) -> None:
        self.set_muted(not self.muted)

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        self._mute_button.props(f"icon={'volume_off' if muted else 'volume_up'}")
        self.waveform.style(f"opacity: {0.4 if muted else 1}")
        if self._on_mute_change is not None:
            self._on_mute_change(self.channel, muted)
