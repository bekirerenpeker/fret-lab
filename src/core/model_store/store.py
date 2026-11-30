"""Installed models: what is on disk, downloading (with progress and cancel), deleting, the Hugging Face token.

A download goes to <file>.part next to the target and is renamed once complete (and its checksum
matches, if the catalogue has one), so a cancelled or broken download never looks installed.
"""

import hashlib
import zipfile
from collections.abc import Callable

import orjson
import requests

from core.constants import MODELS_FOLDER
from core.model_store.catalog import CATALOG, CatalogModel

STORE_FILE = MODELS_FOLDER / "store.json"
CHUNK = 1 << 20

ProgressFn = Callable[[int, int], None]  # (bytes done, bytes in total; 0 = not known yet)
CancelFn = Callable[[], bool]


class DownloadCancelled(Exception):
    pass


def is_installed(model_id: str) -> bool:
    """True if every file of the model is there (models not in the catalogue count as installed)."""
    model = CATALOG.get(model_id)
    return model is None or all((MODELS_FOLDER / f.name).is_file() for f in model.files)


def size_on_disk_mb(model: CatalogModel) -> float:
    files = [MODELS_FOLDER / f.name for f in model.files]
    return sum(f.stat().st_size for f in files if f.is_file()) / 1e6


def missing_message(model_id: str) -> str:
    return f'"{CATALOG[model_id].name}" is not installed: install it from "Models…" in the home page menu.'


def load_token() -> str:
    return orjson.loads(STORE_FILE.read_bytes()).get("hf_token", "") if STORE_FILE.is_file() else ""


def save_token(token: str) -> None:
    MODELS_FOLDER.mkdir(exist_ok=True)
    data = orjson.loads(STORE_FILE.read_bytes()) if STORE_FILE.is_file() else {}
    data["hf_token"] = token.strip()
    STORE_FILE.write_bytes(orjson.dumps(data, option=orjson.OPT_INDENT_2))


def download(model: CatalogModel, on_progress: ProgressFn | None = None, should_cancel: CancelFn | None = None) -> None:
    """Download the model's missing files. Raises DownloadCancelled, or RuntimeError when it fails."""
    MODELS_FOLDER.mkdir(exist_ok=True)
    missing = [f for f in model.files if not (MODELS_FOLDER / f.name).is_file()]
    total = int(sum(f.size_mb for f in missing) * 1e6)  # until the real sizes are known
    done = 0
    headers = {}
    token = load_token()
    if model.gated and not token:
        raise RuntimeError(
            "this model needs a Hugging Face token: accept its licence on its page (Request access), then "
            "enter your token at the top of the Note extraction tab"
        )
    if model.gated and token:
        headers["Authorization"] = f"Bearer {token}"
    for file in missing:
        target = MODELS_FOLDER / file.name
        target.parent.mkdir(parents=True, exist_ok=True)  # models with several files have a folder
        part = target.with_name(target.name + ".part")
        errors = []
        for url in file.urls:
            try:
                with requests.get(url, stream=True, timeout=60, headers=headers) as response:
                    if response.status_code in (401, 403) and model.gated:
                        raise RuntimeError(
                            "no access: accept the licence on its Hugging Face page and enter your token"
                        )
                    response.raise_for_status()
                    length = int(response.headers.get("content-length", 0))
                    if length:
                        total += length - int(file.size_mb * 1e6)
                    digest = hashlib.sha256()
                    got = 0
                    with open(part, "wb") as out:
                        for chunk in response.iter_content(CHUNK):
                            if should_cancel and should_cancel():
                                raise DownloadCancelled()
                            out.write(chunk)
                            digest.update(chunk)
                            got += len(chunk)
                            if on_progress:
                                on_progress(done + got, total)
                if file.sha256 and digest.hexdigest() != file.sha256:
                    raise RuntimeError("the downloaded file is not the expected one (checksum differs)")
                if file.zip_member:  # keep only the one file from the zip
                    with zipfile.ZipFile(part) as archive:
                        unpacked = target.with_name(target.name + ".unpacked")
                        unpacked.write_bytes(archive.read(file.zip_member))
                    part.unlink()
                    unpacked.replace(target)
                else:
                    part.replace(target)
                done += got
                break
            except DownloadCancelled:
                part.unlink(missing_ok=True)
                raise
            except (requests.RequestException, RuntimeError, OSError, zipfile.BadZipFile, KeyError) as e:
                part.unlink(missing_ok=True)
                errors.append(f"{url}: {e}")
        else:
            raise RuntimeError(f"Could not download {file.name}: " + "; ".join(errors))


def delete(model: CatalogModel) -> None:
    if model.built_in:
        raise ValueError(f"{model.name} is built in")
    for file in model.files:
        path = MODELS_FOLDER / file.name
        path.unlink(missing_ok=True)
        for folder in path.parents:  # its now empty folders (inside the models folder)
            if folder == MODELS_FOLDER or not folder.is_relative_to(MODELS_FOLDER) or any(folder.iterdir()):
                break
            folder.rmdir()
