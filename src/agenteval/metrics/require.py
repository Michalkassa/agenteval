"""Decide a workflow's `require` rules from the metrics (design 6.15).

A rule is written like a check, with the same combinators and matchers, but looks at
`metrics` (the tree from `metrics.engine`) or `usage` (the mean per run) instead of one
run. Each rule must hold in every setting. A metric that is not there is an error, never
a pass (design 9.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agenteval.core.types import Missing, Run, setting_name
from agenteval.evaluation.combinators import evaluate
from agenteval.evaluation.matchers import READ_SUBJECT, MatchResult, combine, error, match_all
from agenteval.evaluation.subjects import Share, follow, usage
from agenteval.metrics.engine import compute

MEASURED = ("tokens", "steps", "seconds", "turns")


@dataclass(frozen=True)
class RuleResult:
    rule: str
    setting: str
    passed: bool | None  # None is an error: the rule could not be decided
    explanation: str


def check_require(require: dict[str, Any], runs: list[Run]) -> list[RuleResult]:
    """Every rule in every setting, in the order written."""
    metrics = compute(runs)
    values = {
        setting: {"metrics": metrics.subject(setting), "usage": _usage(runs, setting)}
        for setting in metrics.by_setting
    }
    return [
        RuleResult(rule, setting, result.passed, result.explanation)
        for rule, spec in require.items()
        for setting, found in values.items()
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


def _decide(spec: Any, values: dict[str, Any]) -> MatchResult:
    def read(path: Any) -> Any:  # the other side of `gap_to` and `ratio_to`
        if not isinstance(path, dict) or len(path) != 1:
            return Missing(f"the subject {path!r}")
        [(name, rest)] = path.items()
        return follow(name, values[name], rest) if name in values else Missing(name)

    token = READ_SUBJECT.set(read)
    try:
        return evaluate(spec, lambda leaf: _subjects(leaf, values))
    except Exception as e:  # noqa: BLE001 - a broken rule is an error, and the others still count
        return error(f"the rule could not be decided: {type(e).__name__}: {e}")
    finally:
        READ_SUBJECT.reset(token)


def _subjects(spec: dict[str, Any], values: dict[str, Any]) -> MatchResult:
    results = []
    for name, inner in spec.items():
        if name not in values:
            return error(f"require rules look at metrics and usage, not {name!r}")
        result = match_all(values[name], inner)
        results.append(MatchResult(result.passed, result.value, f"{name}: {result.explanation}"))
    return combine(results)


def _usage(runs: list[Run], setting: str) -> dict[str, Any]:
    used = [
        usage(Share(run))
        for run in runs
        if not run.is_control and not run.is_smoke and setting_name(run.setting) == setting
    ]
    means: dict[str, Any] = {name: sum(u[name] for u in used) / len(used) for name in MEASURED}
    return {**means, "cost": Missing("usage → cost")}
