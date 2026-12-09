"""Aggregate scores per check, dimension, split and setting (design 4.1, 6.15, 10).

Produces the tree behind the `metrics` subject, one per setting:
    metrics -> <check> | <dimension> | critical | all | dev | held_out
    each -> runs, passes, errors, pass_rate, ci_lower, ci_upper,
            pass_at_1, pass_at_k, pass_all_k, k

An error is never a pass, so it counts against the pass rate; `errors` says how many.
pass@1 gives every test the same weight. pass@k and pass^k use k = the fewest runs any
test has (the workflow's `repeats`). A dimension's `score` is the mean of its checks'
pass rates, weighted by each check's `weight`. Control runs and human agreement come
with review (v0.4).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from agenteval.core.types import Run
from agenteval.evaluation.evaluator import Evaluator
from agenteval.metrics.stats import pass_all_k, pass_at_k, wilson_interval
from agenteval.review.store import Verdict

AGREEMENT_THRESHOLD = 0.7  # design 8
DEFAULT_SETTING = "default"
UNASSIGNED = "unassigned"

Outcomes = dict[str, list[bool | None]]  # test id -> one outcome per run


@dataclass
class Metrics:
    by_setting: dict[str, dict[str, Any]] = field(default_factory=dict)

    def subject(self, setting: str | None = None) -> dict[str, Any]:
        """The `metrics` subject for `require` rules: checks, dimensions and splits side by side."""
        name = setting or (
            next(iter(self.by_setting)) if len(self.by_setting) == 1 else DEFAULT_SETTING
        )
        found = self.by_setting.get(name)
        if found is None:
            raise KeyError(
                f"no runs in setting {name!r}; the settings are {', '.join(self.by_setting)}"
            )
        return {**found["dimensions"], **found["checks"], **found["splits"]}


def setting_name(setting: dict[str, Any]) -> str:
    return ",".join(f"{k}={v}" for k, v in sorted(setting.items())) or DEFAULT_SETTING


def compute(runs: list[Run], verdicts: Iterable[Verdict] = ()) -> Metrics:
    """Metrics for every setting in `runs`, leaving out control runs."""
    grouped: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        if not run.is_control:
            grouped[setting_name(run.setting)].append(run)
    return Metrics({name: _for_setting(group) for name, group in grouped.items()})


def _for_setting(runs: list[Run]) -> dict[str, Any]:
    evaluator = Evaluator()
    checks: dict[str, Outcomes] = defaultdict(lambda: defaultdict(list))
    splits: dict[str, Outcomes] = defaultdict(lambda: defaultdict(list))
    specs: dict[str, dict[str, Any]] = {}
    for run in runs:
        for score in run.scores:
            checks[score.check][run.test.id].append(score.passed)
            specs.setdefault(score.check, run.test.checks.get(score.check) or {})
        passed = evaluator.run_passed(run.scores, run.test.checks)
        splits["all"][run.test.id].append(passed)
        splits["held_out" if run.test.held_out else "dev"][run.test.id].append(passed)
        critical = [
            s.passed
            for s in run.scores
            if _field(run.test.checks.get(s.check), "severity") == "critical"
        ]
        if critical:
            splits["critical"][run.test.id].append(
                False if False in critical else None if None in critical else True
            )
    check_rates = {name: rate(outcomes) for name, outcomes in checks.items()}
    return {
        "checks": check_rates,
        "dimensions": _dimensions(check_rates, specs),
        "splits": {name: rate(outcomes) for name, outcomes in splits.items()},
    }


def rate(outcomes: Outcomes) -> dict[str, Any]:
    """Pass rate with its Wilson interval, pass@1, pass@k and pass^k for one set of outcomes."""
    every = [o for runs in outcomes.values() for o in runs]
    n, passes = len(every), every.count(True)
    low, high = wilson_interval(passes, n)
    k = min(len(runs) for runs in outcomes.values())
    per_test = [(len(runs), runs.count(True)) for runs in outcomes.values()]
    return {
        "runs": n,
        "passes": passes,
        "errors": every.count(None),
        "pass_rate": passes / n,
        "ci_lower": low,
        "ci_upper": high,
        "pass_at_1": sum(c / t for t, c in per_test) / len(per_test),
        "k": k,
        "pass_at_k": sum(pass_at_k(t, c, k) for t, c in per_test) / len(per_test),
        "pass_all_k": sum(pass_all_k(t, c, k) for t, c in per_test) / len(per_test),
    }


def _dimensions(
    rates: dict[str, dict[str, Any]], specs: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    weighted: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for name, found in rates.items():
        dimension = str(_field(specs[name], "dimension") or UNASSIGNED)
        weight = _field(specs[name], "weight")
        weighted[dimension].append((1.0 if weight is None else float(weight), found["pass_rate"]))
    return {dimension: _weighted(pairs) for dimension, pairs in weighted.items()}


def _weighted(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    """The weighted mean; no score when every weight is 0."""
    total = sum(weight for weight, _ in pairs)
    score = sum(weight * value for weight, value in pairs) / total if total else None
    return {"score": score, "checks": len(pairs)}


def _field(spec: Any, name: str) -> Any:
    return spec.get(name) if isinstance(spec, dict) else None
