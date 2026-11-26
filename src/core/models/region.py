from dataclasses import dataclass, field


@dataclass
class Region:
    guid: str
    name: str
    color: str  # hex "#rrggbb": fits in JSON as-is and the browser draws it directly
    start_sec: float
    end_sec: float
    # settings of later systems, one section each, e.g. {"notes": {...NoteSettings}}; missing = defaults
    settings: dict[str, dict] = field(default_factory=dict)
