"""Planner (design 4.1, 4.2, 10).

Runs = tests x `vary` combinations x `repeats`, plus one run per test per
control agent. Held-out tests only with `--held-out`. Repeat i uses the same
seed in every `vary` setting, so comparisons are paired.
"""

from __future__ import annotations

import hashlib
import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from agenteval.core.types import Test
from agenteval.errors import did_you_mean
from agenteval.language.schema.common import REVIEW_DEFAULTS, Review
from agenteval.language.schema.workflow import WorkflowFile


@dataclass
class PlannedRun:
    test: Test
    setting: dict[str, Any]  # one `vary` combination, keyed by dotted path
    repeat: int
    seed: int
    control: str | None = None  # control agent path, if this is a control run


@dataclass
class Plan:
    smoke: list[PlannedRun] = field(default_factory=list)  # empty if the workflow has no `smoke:`
    runs: list[PlannedRun] = field(default_factory=list)
    review_load: int = 0  # expected number of runs sent to human review
    settings: list[dict[str, Any]] = field(default_factory=list)  # every `vary` combination
    tests: list[Test] = field(default_factory=list)  # the tests chosen, in suite order
    held_out_left_out: int = 0  # held-out tests left out because `--held-out` was not given

    @property
    def controls(self) -> list[PlannedRun]:
        return [run for run in self.runs if run.control is not None]

    @property
    def main(self) -> list[PlannedRun]:
        return [run for run in self.runs if run.control is None]


class PlanError(ValueError):
    """The options ask for something the workflow does not have."""


def vary_combinations(
    vary: dict[str, Any] | None, overrides: dict[str, Any]
) -> list[dict[str, Any]]:
    """Cartesian product of `vary` values, after applying `--vary a.b.c=x` overrides.

    Each combination maps a dotted path (`agent.config.model`) to one value, in the
    order the workflow lists them. An override pins a varied setting to one value,
    or adds a setting the workflow does not vary. With nothing to vary there is one
    combination, the empty one.
    """
    axes = dict(_flatten(vary or {}))
    for path, value in overrides.items():
        axes[path] = [value]
    names = list(axes)
    return [dict(zip(names, values, strict=True)) for values in itertools.product(*axes.values())]


def _flatten(tree: dict[str, Any], prefix: str = "") -> list[tuple[str, list[Any]]]:
    out: list[tuple[str, list[Any]]] = []
    for key, value in tree.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            out += _flatten(value, path)
        else:
            out.append((path, list(value)))
    return out


def seed_for(test_id: str, repeat: int) -> int:
    """The seed of one repeat of one test: the same in every setting, so pairs compare."""
    digest = hashlib.sha256(f"{test_id}#{repeat}".encode()).digest()
    return int.from_bytes(digest[:4], "big")


def selects(test_id: str, name: str) -> bool:
    """Whether `name` picks out this test: its id, or whole names in it.

    `spots-leak`, `leakage/spots-leak` and `leakage` (a group) all pick
    `basic/leakage/spots-leak`; `leak` picks nothing.
    """
    return f"/{name.strip('/')}/" in f"/{test_id}/"


def build_plan(
    workflow: WorkflowFile,
    tests: list[Test],
    *,
    held_out: bool = False,
    only_tests: list[str] | None = None,
    tags: list[str] | None = None,
    vary_overrides: dict[str, Any] | None = None,
) -> Plan:
    """Every run a workflow makes, before anything runs.

    Raises PlanError for a `--tests` name or smoke test that picks no test, and for
    a held-out smoke test.
    """
    for name in only_tests or []:
        _must_pick(name, tests, "--tests")
    chosen = [
        test
        for test in tests
        if (held_out or not test.held_out)
        and (not only_tests or any(selects(test.id, n) for n in only_tests))
        and (not tags or set(tags) & set(test.tags))
    ]
    left_out = 0
    if not held_out:
        left_out = sum(
            1
            for test in tests
            if test.held_out and (not only_tests or any(selects(test.id, n) for n in only_tests))
        )
    settings = vary_combinations(workflow.vary, vary_overrides or {})

    plan = Plan(settings=settings, tests=chosen, held_out_left_out=left_out)
    if workflow.smoke is not None:
        smoke_tests: list[Test] = []
        for name in workflow.smoke.tests:
            picked = _must_pick(name, tests, "smoke")
            for test in picked:
                if test.held_out:
                    raise PlanError(
                        f"smoke test {test.id!r} is held out; held-out tests run only for "
                        "final results, never as a quick check."
                    )
                if test not in smoke_tests:
                    smoke_tests.append(test)
        plan.smoke = [
            PlannedRun(test, setting, repeat, seed_for(test.id, repeat))
            for test in smoke_tests
            for setting in settings
            for repeat in range(workflow.smoke.repeats)
        ]
    plan.runs = [
        PlannedRun(test, setting, repeat, seed_for(test.id, repeat))
        for test in chosen
        for setting in settings
        for repeat in range(workflow.repeats)
    ]
    plan.runs += [
        PlannedRun(test, {}, 0, seed_for(test.id, 0), control=control)
        for control in workflow.controls
        for test in chosen
    ]
    plan.review_load = math.ceil(round(sum(_sample(run.test, workflow) for run in plan.main), 6))
    return plan


def _must_pick(name: str, tests: list[Test], option: str) -> list[Test]:
    picked = [test for test in tests if selects(test.id, name)]
    if not picked:
        names = {part for test in tests for part in test.id.split("/")} | {t.id for t in tests}
        hint = did_you_mean(name, names)
        raise PlanError(f"{option} {name!r} picks no test." + (f" {hint}" if hint else ""))
    return picked


def _sample(test: Test, workflow: WorkflowFile) -> float:
    """Share of this test's runs sampled for review: test, then workflow, then defaults."""
    review = (workflow.review or Review()).model_dump(exclude_none=True)
    review |= {k: v for k, v in test.review.items() if v is not None}
    sample = review.get("sample", REVIEW_DEFAULTS.sample)
    return float(sample if sample is not None else 0)


def format_plan(plan: Plan, workflow: WorkflowFile, source: str) -> str:
    """The plan as people read it: totals, then runs per test, setting and control."""
    lines = [f"Plan for {workflow.workflow} ({source})", ""]
    main, controls = plan.main, plan.controls
    tests, settings = len(plan.tests), len(plan.settings)
    total = len(plan.smoke) + len(plan.runs)
    lines.append(
        f"  {_count(total, 'run')}: {_count(tests, 'test')} × {_count(settings, 'setting')} × "
        f"{_count(workflow.repeats, 'repeat')} = {len(main)}"
        + (f", plus {_count(len(controls), 'control run')}" if controls else "")
        + (f", plus {_count(len(plan.smoke), 'smoke run')} first" if plan.smoke else "")
    )
    if plan.held_out_left_out:
        n = plan.held_out_left_out
        it = "it" if n == 1 else "them"
        lines.append(f"  {_count(n, 'held-out test')} left out; add --held-out to include {it}")
    review = (workflow.review or Review()).resolved()
    always = ", ".join(review.always or [])
    lines.append(
        f"  Review: about {_count(plan.review_load, 'run')} sampled"
        + (f", plus every run listed in always: {always}" if always else "")
    )

    if plan.smoke:
        lines += ["", "Smoke tests run first; the rest runs only if they pass."]
        lines += _table("Smoke test", _tally(run.test.id for run in plan.smoke))
    lines.append("")
    lines += _table("Test", _tally(run.test.id for run in main))
    lines.append("")
    lines += _table("Setting", _tally(_setting(run.setting) for run in main))
    if controls:
        lines.append("")
        lines += _table("Control", _tally(str(run.control) for run in controls))
    return "\n".join(lines)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def _setting(setting: dict[str, Any]) -> str:
    if not setting:
        return "(the agent's own settings)"
    return ", ".join(f"{path}={value}" for path, value in setting.items())


def _tally(names: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return counts


def _table(heading: str, counts: dict[str, int]) -> list[str]:
    width = max([len(heading), *(len(name) for name in counts)])
    rows = [f"{heading:<{width}}  Runs"]
    rows += [f"{name:<{width}}  {count:>4}" for name, count in counts.items()]
    return rows
