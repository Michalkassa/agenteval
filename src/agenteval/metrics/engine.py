"""Aggregate scores per check, dimension, split and setting (design 4.1, 6.15, 10).

Produces the tree behind the `metrics` subject, one per setting:
    metrics -> <check> | <dimension> | critical | all | dev | held_out
    each -> runs, passes, errors, pass_rate, ci_lower, ci_upper,
            pass_at_1, pass_at_k, pass_all_k, k
    metrics -> controls -> caught, when any control agent ran
    metrics -> coverage -> never_failed, the checks that failed on no run or control

An error is never a pass, so it counts against the pass rate; `errors` says how many.
pass@1 gives every test the same weight. pass@k and pass^k use k = the fewest runs any
test has (the workflow's `repeats`). A dimension's `score` is the mean of its checks'
pass rates, weighted by each check's `weight`.

Each check and dimension also gets `human_agreement`, Cohen's kappa between the
automatic verdicts and the reviewers' (one pair per reviewer's latest verdict; errors
left out), and `confirmed`: its picked runs all reviewed and agreement at least 0.7
(design 8). A judge check's reviews count only for the judge they reviewed. Both are
worked out per check across every setting, as the review sample is drawn across them;
a dimension pools its checks' pairs and is confirmed when all its checks are.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from agenteval.core.types import DEFAULT_SETTING, Run, setting_name
from agenteval.evaluation.evaluator import Evaluator
from agenteval.metrics.coverage import controls_caught, coverage
from agenteval.metrics.stats import cohen_kappa, pass_all_k, pass_at_k, wilson_interval
from agenteval.review.status import judged, statuses
from agenteval.review.store import Verdict

AGREEMENT_THRESHOLD = 0.7  # design 8
UNASSIGNED = "unassigned"

Outcomes = dict[str, list[bool | None]]  # test id -> one outcome per run
Pairs = list[tuple[bool, bool]]  # (automatic verdict, a reviewer's verdict)


@dataclass(frozen=True)
class HumanAgreement:
    """How far reviewers agree with one check's verdicts."""

    pairs: Pairs
    confirmed: bool


@dataclass
class Metrics:
    by_setting: dict[str, dict[str, Any]] = field(default_factory=dict)
    controls_caught: float | None = None  # None when no control ran
    never_failed: list[str] = field(default_factory=list)  # checks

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
        caught = self.controls_caught
        controls = {} if caught is None else {"controls": {"caught": caught}}
        return {
            **found["dimensions"],
            **found["checks"],
            **found["splits"],
            **controls,
            "coverage": {"never_failed": self.never_failed},
        }


def compute(runs: list[Run], verdicts: Iterable[Verdict] = ()) -> Metrics:
    """Metrics for every setting in `runs`. Control runs count only towards `controls`
    and `coverage`, and smoke runs towards nothing."""
    runs = [run for run in runs if not run.is_smoke]
    grouped: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        if not run.is_control:
            grouped[setting_name(run.setting)].append(run)
    agreement = _human_agreement(
        [run for group in grouped.values() for run in group], list(verdicts)
    )
    return Metrics(
        {name: _for_setting(group, agreement) for name, group in grouped.items()},
        controls_caught(runs),
        [row.check for row in coverage(runs) if row.never_failed],
    )


def _human_agreement(runs: list[Run], verdicts: list[Verdict]) -> dict[str, HumanAgreement]:
    """Each check's (automatic, human) pairs, and whether it is confirmed."""
    reviewed = judged(verdicts, runs)
    pairs: dict[str, Pairs] = defaultdict(list)
    for run in runs:
        for score in run.scores:
            if score.passed is not None:
                human = reviewed.get((run.id, score.check), {}).values()
                pairs[score.check] += [(score.passed, passed) for passed in human]
    done = {s.check for s in statuses(runs, verdicts, None) if s.reviewed == s.picked}
    return {
        check: HumanAgreement(found, check in done and _meets(_kappa(found)))
        for check, found in pairs.items()
    }


def _kappa(pairs: Pairs) -> float | None:
    if not pairs:
        return None
    automatic, human = zip(*pairs, strict=True)
    return cohen_kappa(automatic, human)


def _meets(kappa: float | None) -> bool:
    return kappa is not None and kappa >= AGREEMENT_THRESHOLD


def _for_setting(runs: list[Run], agreement: dict[str, HumanAgreement]) -> dict[str, Any]:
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
    found = {name: agreement.get(name, HumanAgreement([], False)) for name in checks}
    return {
        "checks": {
            name: {**r, **_confirmation(found[name].pairs, found[name].confirmed)}
            for name, r in check_rates.items()
        },
        "dimensions": _dimensions(check_rates, specs, found),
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
    rates: dict[str, dict[str, Any]],
    specs: dict[str, dict[str, Any]],
    agreement: dict[str, HumanAgreement],
) -> dict[str, Any]:
    weighted: dict[str, list[tuple[float, float]]] = defaultdict(list)
    members: dict[str, list[HumanAgreement]] = defaultdict(list)
    for name, found in rates.items():
        dimension = str(_field(specs[name], "dimension") or UNASSIGNED)
        weight = _field(specs[name], "weight")
        weighted[dimension].append((1.0 if weight is None else float(weight), found["pass_rate"]))
        members[dimension].append(agreement[name])
    return {
        dimension: {
            **_weighted(pairs),
            **_confirmation(
                [pair for a in members[dimension] for pair in a.pairs],
                all(a.confirmed for a in members[dimension]),
            ),
        }
        for dimension, pairs in weighted.items()
    }


def _confirmation(pairs: Pairs, confirmed: bool) -> dict[str, Any]:
    return {"human_agreement": _kappa(pairs), "confirmed": confirmed}


def _weighted(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    """The weighted mean; no score when every weight is 0."""
    total = sum(weight for weight, _ in pairs)
    score = sum(weight * value for weight, value in pairs) / total if total else None
    return {"score": score, "checks": len(pairs)}


def _field(spec: Any, name: str) -> Any:
    return spec.get(name) if isinstance(spec, dict) else None
