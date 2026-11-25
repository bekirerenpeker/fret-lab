from dataclasses import dataclass


@dataclass
class TrackSource:
    type: str
    original: str | dict


@dataclass
class TrackAudio:
    file: str
    sample_rate: int
    channels: int
    duration_sec: float


@dataclass
class Track:
    guid: str
    name: str
    created_at: str
    source: TrackSource
    audio: TrackAudio

    @classmethod
    def from_dict(cls, d: dict) -> "Track":
        return cls(
            **{
                **d,
                "source": TrackSource(**d["source"]),
                "audio": TrackAudio(**d["audio"]),
            }
        )
