"""Decide a workflow's `require` rules from the metrics (design 6.15).

A rule is written like a check, with the same combinators and matchers, but looks at
`metrics` (the tree from `metrics.engine`) or `usage` (the mean per run) instead of one
run. Each rule must hold in every setting. A metric that is not there is an error, never
a pass (design 9.3).

`no_drop_vs: baseline/main` is decided here rather than by a matcher, since it needs to
know which metric it stands under to find the same one in the baseline.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agenteval.core.types import Missing, Run, setting_name
from agenteval.evaluation.combinators import evaluate
from agenteval.evaluation.matchers import (
    READ_SUBJECT,
    MatchResult,
    combine,
    error,
    match_all,
    verdict,
)
from agenteval.evaluation.subjects import Share, follow, usage
from agenteval.metrics.baseline import Baseline, BaselineError, load_baseline
from agenteval.metrics.engine import compute

MEASURED = ("tokens", "steps", "seconds", "turns")
NO_DROP = "no_drop_vs"
NOISE = "noise"


@dataclass(frozen=True)
class RuleResult:
    rule: str
    setting: str
    passed: bool | None  # None is an error: the rule could not be decided
    explanation: str


@dataclass(frozen=True)
class NoDrop:
    """A `no_drop_vs` in a rule, and where it stands under `metrics`."""

    path: tuple[str, ...]
    reference: Any
    tolerance: Any


@dataclass(frozen=True)
class Measured:
    """What the rules look at in one setting, and where baselines are."""

    setting: str
    values: dict[str, Any]
    project: Path
    only_setting: bool


def check_require(
    require: dict[str, Any], runs: list[Run], project: Path | None = None
) -> list[RuleResult]:
    """Every rule in every setting, in the order written. Baselines are read from
    `project` (default: the current folder)."""
    metrics = compute(runs)
    measured = [
        Measured(
            setting,
            {"metrics": metrics.subject(setting), "usage": _usage(runs, setting)},
            project or Path.cwd(),
            len(metrics.by_setting) == 1,
        )
        for setting in metrics.by_setting
    ]
    return [
        RuleResult(rule, found.setting, result.passed, result.explanation)
        for rule, spec in require.items()
        for found in measured
        for result in [_decide(spec, found)]
    ]


def names_metric(spec: Any, name: str) -> bool:
    """Whether a rule looks at this metric anywhere, such as `held_out` inside `gap_to`."""
    if isinstance(spec, list):
        return any(names_metric(item, name) for item in spec)
    if not isinstance(spec, dict):
        return False
    metrics = spec.get("metrics")
    if metrics == name or (isinstance(metrics, dict) and name in metrics):
        return True
    return any(names_metric(inner, name) for inner in spec.values())


def _decide(spec: Any, measured: Measured) -> MatchResult:
    values = measured.values

    def read(path: Any) -> Any:  # the other side of `gap_to` and `ratio_to`
        if not isinstance(path, dict) or len(path) != 1:
            return Missing(f"the subject {path!r}")
        [(name, rest)] = path.items()
        return follow(name, values[name], rest) if name in values else Missing(name)

    token = READ_SUBJECT.set(read)
    try:
        return evaluate(spec, lambda leaf: _subjects(leaf, measured))
    except Exception as e:  # noqa: BLE001 - a broken rule is an error, and the others still count
        return error(f"the rule could not be decided: {type(e).__name__}: {e}")
    finally:
        READ_SUBJECT.reset(token)


def _subjects(spec: dict[str, Any], measured: Measured) -> MatchResult:
    results = []
    for name, inner in spec.items():
        if name not in measured.values:
            return error(f"require rules look at metrics and usage, not {name!r}")
        drops: list[NoDrop] = []
        if name == "metrics":
            inner = _take_drops(inner, (), drops)
        found = [_no_drop(drop, measured) for drop in drops]
        if inner or not drops:  # what is left for the matchers
            found.insert(0, match_all(measured.values[name], inner))
        results += [MatchResult(r.passed, r.value, f"{name}: {r.explanation}") for r in found]
    return combine(results)


def _take_drops(spec: Any, path: tuple[str, ...], drops: list[NoDrop]) -> Any:
    """`spec` without its `no_drop_vs` rules, which are added to `drops`."""
    if not isinstance(spec, dict):
        return spec
    rest = dict(spec)
    if NO_DROP in rest:
        drops.append(NoDrop(path, rest.pop(NO_DROP), rest.pop("tolerance", 0)))
    kept = {}
    for key, inner in rest.items():
        left = _take_drops(inner, (*path, str(key)), drops)
        if left != {} or inner == {}:
            kept[key] = left
    return kept


def _no_drop(drop: NoDrop, measured: Measured) -> MatchResult:
    """Whether a metric is no worse than in the baseline, beyond the tolerance."""
    where = " → ".join(drop.path)
    try:
        baseline = _same_setting(load_baseline(measured.project, str(drop.reference)), measured)
    except BaselineError as e:
        return error(f"{where}: {e}")
    now, before = _at(measured.values["metrics"], drop.path), _at(baseline, drop.path)
    for value, place in ((now, "these results"), (before, str(drop.reference))):
        if isinstance(value, bool) or not isinstance(value, int | float):
            return error(f"{where} is not a number in {place}, so 'no_drop_vs' cannot be checked")
    if drop.tolerance == NOISE:
        if drop.path[-1] != "pass_rate":
            return error(f"{where}: 'tolerance: noise' is only for pass_rate")
        entries = _at(measured.values["metrics"], drop.path[:-1]), _at(baseline, drop.path[:-1])
        allowed = math.hypot(before - entries[1]["ci_lower"], entries[0]["ci_upper"] - now)
    elif isinstance(drop.tolerance, int | float) and not isinstance(drop.tolerance, bool):
        allowed = float(drop.tolerance)
    else:
        allowed = -1.0
    if allowed < 0:
        return error(f"{where}: 'tolerance' needs a number of 0 or more, or noise")
    shown = f"{where}: {now:.3g}, and {before:.3g} in {drop.reference}"
    fell = round(before - now, 10)  # 0.8 - 0.7 is 0.1
    return verdict(
        fell <= round(allowed, 10),
        f"{shown}: no drop beyond {allowed:.2g}",
        f"{shown}: a drop of {fell:.2g}, more than the {allowed:.2g} allowed",
    )


def _same_setting(baseline: Baseline, measured: Measured) -> dict[str, Any]:
    """The baseline's metrics for this setting; its name is ignored when each has only one."""
    if measured.only_setting and len(baseline) == 1:
        return next(iter(baseline.values()))
    if measured.setting not in baseline:
        raise BaselineError(f"the baseline has no setting {measured.setting!r}")
    return baseline[measured.setting]


def _at(tree: Any, path: tuple[str, ...]) -> Any:
    """What `path` leads to in a metrics tree; None when it is not there."""
    for key in path:
        tree = tree.get(key) if isinstance(tree, dict) else None
    return tree


def _usage(runs: list[Run], setting: str) -> dict[str, Any]:
    used = [
        usage(Share(run))
        for run in runs
        if not run.is_control and not run.is_smoke and setting_name(run.setting) == setting
    ]
    means: dict[str, Any] = {name: sum(u[name] for u in used) / len(used) for name in MEASURED}
    return {**means, "cost": Missing("usage → cost")}
