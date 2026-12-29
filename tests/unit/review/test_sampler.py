"""Picking checks on runs for blind human review (design 8)."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.language.schema.common import Review
from agenteval.review.sampler import ReviewItem, sample_runs

CHECKS: dict[str, Any] = {
    "leak-handled": {"output": {"contains": "churn_date"}, "severity": "critical"},
    "wrote-report": {"files": {"report.md": {"exists": True}}},
    "polite": {"output": {"contains": "thanks"}, "severity": "minor"},
}

NOTHING = Review(sample=0, always=[])


def make_run(
    number: int,
    outcomes: dict[str, bool | None] | None = None,
    *,
    test: str = "churn/spots-leak",
    setting: dict[str, Any] | None = None,
    checks: dict[str, Any] | None = None,
    review: dict[str, Any] | None = None,
    is_control: bool = False,
) -> Run:
    """A run of `test` where every check passed, except those given in `outcomes`."""
    checks = checks or CHECKS
    outcomes = outcomes or {}
    scores = [Score(name, outcomes.get(name, True), 1.0, "") for name in checks]
    return Run(
        f"{test}#{number}",
        Test(id=test, message="m", files=[], context={}, checks=checks, review=review or {}),
        setting or {},
        number,
        is_control,
        RunRecord(None, None, {}, None, 0, "0"),
        scores=scores,
    )


def picked(items: list[ReviewItem]) -> set[tuple[str, str]]:
    """Every (run id, check) pair sent to review."""
    return {(item.run.id, check) for item in items for check in item.checks}


def runs_picked_for(items: list[ReviewItem], check: str) -> list[Run]:
    return [item.run for item in items if check in item.checks]


# Sample size


def test_default_sample_is_a_tenth_of_the_runs_for_every_check() -> None:
    runs = [make_run(n) for n in range(20)]

    items = sample_runs(runs, Review())

    for check in CHECKS:
        assert len(runs_picked_for(items, check)) == 2


def test_sample_is_rounded_up() -> None:
    runs = [make_run(n) for n in range(7)]

    items = sample_runs(runs, Review(sample=0.1))

    for check in CHECKS:
        assert len(runs_picked_for(items, check)) == 1  # 0.7, rounded up


def test_a_share_that_comes_out_whole_is_not_rounded_past_it() -> None:
    runs = [make_run(n) for n in range(100)]

    items = sample_runs(runs, Review(sample=0.07, always=[]))

    assert math.isclose(0.07 * 100, 7) and 0.07 * 100 > 7  # float arithmetic overshoots
    for check in CHECKS:
        assert len(runs_picked_for(items, check)) == 7


def test_nothing_is_picked_with_a_zero_sample_and_nothing_failed() -> None:
    runs = [make_run(n) for n in range(10)]

    assert sample_runs(runs, Review(sample=0)) == []


# always


def test_every_failed_check_is_reviewed_by_default() -> None:
    runs = [make_run(n) for n in range(5)] + [make_run(5, {"wrote-report": False})]

    items = sample_runs(runs, Review(sample=0))

    assert picked(items) == {("churn/spots-leak#5", "wrote-report")}


@pytest.mark.parametrize(
    ("word", "check"),
    [
        ("failed", "leak-handled"),
        ("error", "wrote-report"),
        ("passed", "polite"),
        ("critical", "leak-handled"),
        ("major", "wrote-report"),
        ("minor", "polite"),
    ],
)
def test_always_matches_the_checks_outcome_or_its_severity(word: str, check: str) -> None:
    run = make_run(0, {"leak-handled": False, "wrote-report": None, "polite": True})

    items = sample_runs([run], Review(sample=0, always=[word]))

    assert picked(items) == {("churn/spots-leak#0", check)}


def test_always_critical_reviews_the_critical_check_on_every_run() -> None:
    runs = [make_run(n) for n in range(4)]

    items = sample_runs(runs, Review(sample=0, always=["critical"]))

    assert picked(items) == {(run.id, "leak-handled") for run in runs}


# Where the settings come from: workflow, then test, then check


def test_a_checks_own_review_settings_apply_to_that_check_only() -> None:
    checks = {**CHECKS, "leak-handled": {**CHECKS["leak-handled"], "review": {"sample": 1}}}
    runs = [make_run(n, checks=checks) for n in range(5)]

    items = sample_runs(runs, NOTHING)

    assert picked(items) == {(run.id, "leak-handled") for run in runs}


def test_a_tests_review_settings_replace_the_workflows() -> None:
    reviewed = [make_run(n, test="churn/spots-leak", review={"sample": 1}) for n in range(3)]
    others = [make_run(n, test="churn/other") for n in range(3)]

    items = sample_runs(reviewed + others, NOTHING)

    assert picked(items) == {(run.id, check) for run in reviewed for check in CHECKS}


def test_a_checks_review_settings_replace_the_tests() -> None:
    checks = {**CHECKS, "polite": {**CHECKS["polite"], "review": {"sample": 0}}}
    runs = [make_run(n, checks=checks, review={"sample": 1}) for n in range(3)]

    items = sample_runs(runs, NOTHING)

    assert not runs_picked_for(items, "polite")
    assert len(runs_picked_for(items, "leak-handled")) == 3


# Which runs


def test_the_same_seed_picks_the_same_runs() -> None:
    runs = [make_run(n) for n in range(100)]

    first = sample_runs(runs, Review(sample=0.1), seed=7)
    again = sample_runs(runs, Review(sample=0.1), seed=7)
    other = sample_runs(runs, Review(sample=0.1), seed=8)

    assert picked(first) == picked(again)
    assert picked(first) != picked(other)


def test_the_order_runs_are_given_in_does_not_change_the_sample() -> None:
    runs = [make_run(n) for n in range(50)]

    forwards = sample_runs(runs, Review(sample=0.1), seed=3)
    backwards = sample_runs(list(reversed(runs)), Review(sample=0.1), seed=3)

    assert picked(forwards) == picked(backwards)


def test_the_sample_is_spread_across_settings() -> None:
    small = [make_run(n, setting={"model": "small"}) for n in range(10)]
    large = [make_run(n + 10, setting={"model": "large"}) for n in range(10)]

    items = sample_runs(small + large, Review(sample=0.1))

    for check in CHECKS:
        settings = [run.setting["model"] for run in runs_picked_for(items, check)]
        assert sorted(settings) == ["large", "small"]


def test_control_runs_are_never_reviewed() -> None:
    controls = [make_run(n, {"leak-handled": False}, is_control=True) for n in range(5)]

    assert sample_runs(controls, Review(sample=1, always=["failed", "critical"])) == []


def test_smoke_runs_are_never_reviewed() -> None:
    main = make_run(0, {"leak-handled": False})
    smoke = replace(main, id=f"smoke/{main.id}")

    items = sample_runs([smoke, main], Review(sample=1, always=["failed", "critical"]))

    assert [item.run.id for item in items] == ["churn/spots-leak#0"]


# What comes back


def test_each_run_comes_back_once_with_its_checks_in_written_order() -> None:
    runs = [make_run(0), make_run(1, {"polite": False})]

    items = sample_runs(runs, Review(sample=1))

    assert [(item.run.id, item.checks) for item in items] == [
        ("churn/spots-leak#0", ("leak-handled", "wrote-report", "polite")),
        ("churn/spots-leak#1", ("leak-handled", "wrote-report", "polite")),
    ]
