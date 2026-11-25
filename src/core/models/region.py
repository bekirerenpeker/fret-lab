from dataclasses import dataclass


@dataclass
class Region:
    guid: str
    name: str
    color: str  # hex "#rrggbb": fits in JSON as-is and the browser draws it directly
    start_sec: float
    end_sec: float
