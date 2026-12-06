"""Planner (design 4.1, 4.2, 10).

Runs = tests x `vary` combinations x `repeats`, plus one run per test per
control agent. Held-out tests only with `--held-out`. Repeat i uses the same
seed in every `vary` setting, so comparisons are paired.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agenteval.core.types import Test
from agenteval.language.schema.workflow import WorkflowFile


@dataclass
class PlannedRun:
    test: Test
    setting: dict[str, Any]  # one `vary` combination
    repeat: int
    seed: int
    control: str | None = None  # control agent path, if this is a control run


@dataclass
class Plan:
    smoke: list[PlannedRun] = field(default_factory=list)  # empty if the workflow has no `smoke:`
    runs: list[PlannedRun] = field(default_factory=list)
    review_load: int = 0  # expected number of runs sent to human review


def vary_combinations(
    vary: dict[str, Any] | None, overrides: dict[str, Any]
) -> list[dict[str, Any]]:
    """Cartesian product of `vary` values, after applying `--vary a.b.c=x` overrides."""
    raise NotImplementedError


def build_plan(
    workflow: WorkflowFile,
    tests: list[Test],
    *,
    held_out: bool = False,
    only_tests: list[str] | None = None,
    tags: list[str] | None = None,
    vary_overrides: dict[str, Any] | None = None,
) -> Plan:
    raise NotImplementedError
