from datetime import UTC, datetime
from pathlib import Path

import orjson

from core.constants import PROJECT_METADATA_FILENAME, TRACKS_FOLDER_NAME
from core.models.project import Project
from core.serialize import class_from_dict, dict_from_class

# Characters Windows doesn't allow in folder names
_INVALID_NAME_CHARS = set('<>:"/\\|?*')

# Not stored in project.json: they come from the folder itself (folder name = project name)
_FIELDS_FROM_FOLDER = ("path", "name")


def _check_project_name(project_name: str) -> None:
    if (
        not project_name.strip()
        or project_name in (".", "..")
        or any(c in _INVALID_NAME_CHARS for c in project_name)
        or project_name.endswith((" ", "."))
    ):
        raise ValueError(f"Invalid project name: {project_name!r}")


def create_new_project(project_location: str, project_name: str) -> Project:
    """Make <project_location>/<project_name>/ a project: project.json + tracks/ folder.

    The folder may already exist (e.g. created in the file picker), but must be empty.
    """
    _check_project_name(project_name)
    project_folder = Path(project_location) / project_name
    project_folder.mkdir(exist_ok=True)  # fails if project_location doesn't exist
    if (project_folder / PROJECT_METADATA_FILENAME).exists():
        raise FileExistsError(f"Already a project: {project_folder}")
    if any(project_folder.iterdir()):
        raise FileExistsError(f"Folder is not empty: {project_folder}")
    (project_folder / TRACKS_FOLDER_NAME).mkdir()

    project = Project(
        path=str(project_folder.resolve()),
        name=project_name,
        created_at=datetime.now(UTC).isoformat(),
    )
    data = {
        k: v
        for k, v in dict_from_class(project).items()
        if k not in _FIELDS_FROM_FOLDER
    }
    (project_folder / PROJECT_METADATA_FILENAME).write_bytes(
        orjson.dumps(data, option=orjson.OPT_INDENT_2)
    )
    return project


def load_project_metadata(project_folder: str) -> Project:
    """Read <project_folder>/project.json; path and name are taken from the folder itself."""
    folder = Path(project_folder).resolve()
    data = orjson.loads((folder / PROJECT_METADATA_FILENAME).read_bytes())
    data["path"] = str(folder)
    data["name"] = folder.name
    return class_from_dict(Project, data)


def is_project_valid(project_folder: str) -> bool:
    """True if the folder has a project.json that loads as a Project."""
    try:
        load_project_metadata(project_folder)
    except (OSError, ValueError, TypeError, KeyError):
        # OSError: missing folder/file; ValueError: broken JSON; TypeError/KeyError: wrong contents
        return False
    return True
