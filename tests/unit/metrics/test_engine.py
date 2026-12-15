"""Metrics across runs, against a hand-built fixture (design 10)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.metrics.engine import compute, rate

CHECKS: dict[str, Any] = {
    "names-the-leak": {
        "output": {},
        "dimension": "correctness",
        "severity": "critical",
        "weight": 3,
    },
    "cites-numbers": {"output": {}, "dimension": "correctness"},
    "polite": {"output": {}, "severity": "minor"},
}


def make_run(
    test: str, outcomes: tuple[bool | None, ...], setting: dict[str, Any] | None = None, **kw: Any
) -> Run:
    t = Test(
        id=test,
        message="m",
        files=[],
        context={},
        checks=CHECKS,
        held_out=kw.pop("held_out", False),
    )
    scores = [
        Score(name, o, 1.0 if o else 0.0, "") for name, o in zip(CHECKS, outcomes, strict=True)
    ]
    return Run(
        f"{test}#?",
        t,
        setting or {},
        0,
        kw.pop("is_control", False),
        RunRecord(None, None, {}, None, 0, "0"),
        scores=scores,
    )


# Two tests, two repeats each (names-the-leak, cites-numbers, polite):
RUNS = [
    make_run("a", (True, True, True)),
    make_run("a", (True, False, True)),
    make_run("b", (False, True, True)),
    make_run("b", (None, True, False), held_out=True),
]


def test_per_check_by_hand() -> None:
    leak = compute(RUNS).subject()["names-the-leak"]
    # 2 passes of 4 (the error counts against); a: 2/2, b: 0/2
    assert (leak["runs"], leak["passes"], leak["errors"], leak["pass_rate"]) == (4, 2, 1, 0.5)
    assert leak["pass_at_1"] == 0.5
    assert (leak["k"], leak["pass_at_k"], leak["pass_all_k"]) == (2, 0.5, 0.5)
    assert leak["ci_lower"] == pytest.approx(0.150, abs=1e-3) and leak["ci_upper"] == pytest.approx(
        0.850, abs=1e-3
    )


def test_dimensions_are_weighted_means_of_check_pass_rates() -> None:
    metrics = compute(RUNS).subject()
    # correctness: names-the-leak 0.5 × 3 + cites-numbers 0.75 × 1, over 4
    assert metrics["correctness"] == {
        "score": pytest.approx(0.5625),
        "checks": 2,
        "human_agreement": None,
        "confirmed": False,
    }
    assert metrics["unassigned"] == {
        "score": 0.75,
        "checks": 1,
        "human_agreement": None,
        "confirmed": False,
    }


def test_splits() -> None:
    metrics = compute(RUNS).subject()
    # run passes: 1 (all pass), 2 (cites fails, major), 3 (leak fails), 4 (error, no fail)
    assert metrics["all"]["passes"] == 1 and metrics["all"]["errors"] == 1
    assert metrics["critical"]["passes"] == 2  # names-the-leak passed in runs 1 and 2
    assert (metrics["dev"]["runs"], metrics["held_out"]["runs"]) == (3, 1)


def test_settings_are_kept_apart_and_controls_left_out() -> None:
    runs = [
        *RUNS,
        make_run("a", (False, False, False), {"agent.config.model": "q8"}),
        make_run("a", (False, False, False), is_control=True),
    ]
    metrics = compute(runs)
    assert list(metrics.by_setting) == ["default", "agent.config.model=q8"]
    assert metrics.subject("agent.config.model=q8")["names-the-leak"]["runs"] == 1
    assert metrics.subject("default")["names-the-leak"]["runs"] == 4
    with pytest.raises(KeyError, match="no runs in setting 'q4'"):
        metrics.subject("q4")


def test_k_is_the_fewest_runs_any_test_has() -> None:
    assert rate({"a": [True, True, False], "b": [True]})["k"] == 1


def test_a_weight_of_zero_counts_for_nothing() -> None:
    checks = {**CHECKS, "cites-numbers": {"output": {}, "dimension": "correctness", "weight": 0}}
    run = make_run("a", (True, False, True))
    run.test.checks = checks
    assert compute([run]).subject()["correctness"]["score"] == 1.0
