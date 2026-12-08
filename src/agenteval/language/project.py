"""Finding the project folder (design 4.3, 12).

The project folder is where every file reference is read from: an agent's `eval/`
folder, marked by `agenteval.yaml`. It is found the way git finds `.git`, so
agenteval works from the agent's root, from `eval/` or from anywhere below it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from agenteval.language.schema.project import PROJECT_FILE, ProjectFile


def find_project(start: Path, explicit: Path | None = None) -> Path:
    """The folder named outright, else the nearest one at or above `start` holding
    `agenteval.yaml`, else `start` itself."""
    if explicit is not None:
        return explicit.resolve()
    start = start.resolve()
    for folder in (start, *start.parents):
        if (folder / PROJECT_FILE).is_file():
            return folder
    nested = start / "eval" / PROJECT_FILE  # run from the agent's root
    if nested.is_file():
        return nested.parent
    return start


def from_caller(path: Path, caller: Path) -> Path:
    """A path typed on the command line: from the folder the command was run in when it
    is there, otherwise from the project folder."""
    typed = path if path.is_absolute() else caller / path
    if not typed.exists():
        return path
    try:  # keep it short when it is inside the project (the working folder by now)
        return typed.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        return typed.resolve()


def project_file(project: Path) -> ProjectFile:
    """The project's `agenteval.yaml`, or its defaults when there is none."""
    from agenteval.language.loader import load_file

    path = project / PROJECT_FILE
    if not path.is_file():
        return ProjectFile(project=project.name)
    model = load_file(path).model
    return model if isinstance(model, ProjectFile) else ProjectFile(project=project.name)


def results_folder(project: Path) -> Path:
    """Where results go: the project file's `results`, from the project folder."""
    return (project / project_file(project).results).resolve()


def add_to_python_path(project: Path) -> list[Path]:
    """Put the project folder and the agent's root first on the Python path, so an
    `entry:` finds `adapter.py` and the adapter can import the agent's own code."""
    folders = [project.resolve(), (project / project_file(project).agent_root).resolve()]
    for folder in reversed(folders):
        if str(folder) in sys.path:
            sys.path.remove(str(folder))
        sys.path.insert(0, str(folder))
    return folders
