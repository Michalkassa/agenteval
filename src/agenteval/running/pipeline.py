"""End-to-end pipeline behind `agenteval run` (design 4.2 steps 1-8)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class RunOptions:
    held_out: bool = False
    tests: list[str] | None = None
    tags: list[str] | None = None
    vary: dict[str, Any] | None = None
    repeats: int | None = None
    results_dir: Path = Path("results")


def run_workflow(path: Path, options: RunOptions) -> int:
    """load+validate -> expand -> plan -> run -> evaluate -> sample review
    -> metrics -> require. Returns the exit code (0 all rules pass, 1 otherwise)."""
    raise NotImplementedError
