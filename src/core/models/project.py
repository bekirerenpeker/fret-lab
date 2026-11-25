from dataclasses import dataclass


@dataclass
class Project:
    path: str
    name: str
    created_at: str
