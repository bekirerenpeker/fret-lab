from gui import settings

project_folder: str | None = settings.last_project()  # the open project (the last one, when the app starts)


def open_project(folder: str) -> None:
    """Open this project from now on (and on the next start)."""
    global project_folder
    project_folder = folder
    settings.put(settings.LAST_PROJECT_KEY, folder)


def close_project() -> None:
    """No project open (e.g. its folder is gone): the home page shows how to open one."""
    global project_folder
    project_folder = None
    settings.put(settings.LAST_PROJECT_KEY, None)
