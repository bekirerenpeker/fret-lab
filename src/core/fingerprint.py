"""A fingerprint of what something was made from: to tell later whether its inputs changed since."""

import hashlib
from pathlib import Path

import orjson


def fingerprint(files: list[Path], settings: object) -> str:
    """A hash of the files' bytes (a missing file counts too) and the settings (anything orjson can write)."""
    h = hashlib.sha256()
    for file in files:
        h.update(file.name.encode())
        h.update(file.read_bytes() if file.is_file() else b"\0missing")
        h.update(b"\0")
    h.update(orjson.dumps(settings, option=orjson.OPT_SORT_KEYS))
    return h.hexdigest()
