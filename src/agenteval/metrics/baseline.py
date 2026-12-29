"""Baselines: the metrics of a good run, kept with the tests to compare later runs with.

`agenteval baseline <results> main` writes `baseline/main.json` in the project folder. It
holds only numbers, so it is small enough to commit, and CI can use it without the
results it came from. The `no_drop_vs: baseline/main` rule reads it (design 6.15).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agenteval.metrics.engine import compute
from agenteval.traces.store import ResultsStore

FOLDER = "baseline"
FORMAT = 1

Baseline = dict[str, dict[str, Any]]  # setting → its metrics tree


class BaselineError(Exception):
    """A baseline that cannot be written or read, and why."""


def save_baseline(results: Path, project: Path, name: str = "main") -> Path:
    """Write the results folder's metrics as the baseline `name`, replacing an old one."""
    if name in ("", ".", "..") or "/" in name or "\\" in name:
        raise BaselineError(f"{name!r} cannot be a baseline's name: it must be one plain name")
    metrics = compute(ResultsStore(results).load_runs())
    if not metrics.by_setting:
        raise BaselineError("there are no runs of the agent here to make a baseline from")
    settings = {setting: metrics.subject(setting) for setting in metrics.by_setting}
    path = project / FOLDER / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"format": FORMAT, "settings": settings}, indent=2, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")
    return path


def load_baseline(project: Path, reference: str) -> Baseline:
    """The baseline a rule names, such as `baseline/main`."""
    path = (project / f"{reference}.json").resolve()
    if not path.is_relative_to(project.resolve()):
        raise BaselineError(f"the baseline {reference!r} is outside the project folder")
    if not path.is_file():
        raise BaselineError(
            f"there is no baseline {reference}: make one from a good run with "
            f"`agenteval baseline <results> {path.stem}`"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BaselineError(f"the baseline {reference} cannot be read: {e}") from None
    settings = data.get("settings") if isinstance(data, dict) else None
    if not isinstance(settings, dict) or data.get("format") != FORMAT:
        raise BaselineError(f"{reference} is not a baseline this agenteval can read")
    return settings
