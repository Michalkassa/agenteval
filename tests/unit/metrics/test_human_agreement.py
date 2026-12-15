"""Judge–human agreement and confirmed metrics (design 8, 10, 6.16).

Each check and dimension gets `human_agreement`, Cohen's kappa between the automatic
verdicts and the reviewers' (each reviewer's latest verdict is one pair), and `confirmed`:
every picked run reviewed by as many reviewers as the check needs, and agreement at
least 0.7. A judge check's reviews count only for the judge (model and prompt) whose
verdicts were reviewed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from agenteval.core.types import Judged, Run, RunRecord, Score, Test
from agenteval.metrics.engine import compute
from agenteval.review.store import Verdict

JUDGE = (Judged("judge-model", "prompt-hash"),)
CHECKS: dict[str, Any] = {
    "leak-handled": {"output": {"judge": "Names the leak."}, "dimension": "correctness"},
    "wrote-report": {"files": {}, "dimension": "correctness"},
}


def runs_with(
    leak: list[bool | None],
    report: list[bool | None] | None = None,
    review: dict[str, Any] | None = None,
    setting: dict[str, Any] | None = None,
    first: int = 0,
) -> list[Run]:
    """One run per outcome, every check picked for review; `leak-handled` is a judge check."""
    test = Test("churn/spots-leak", "m", [], {}, CHECKS, review={"sample": 1, **(review or {})})
    runs = []
    for n, passed in enumerate(leak, start=first):
        scores = [Score("leak-handled", passed, 1.0 if passed else 0.0, "", judged=JUDGE)]
        if report is not None:
            scores.append(Score("wrote-report", report[n - first], 1.0, ""))
        record = RunRecord(None, None, {}, None, n, "0")
        runs.append(
            Run(f"churn/spots-leak#{n}", test, setting or {}, n, False, record, scores=scores)
        )
    return runs


def reviews(
    reviewer: str,
    verdicts: list[bool],
    check: str = "leak-handled",
    judged: tuple[Judged, ...] | None = None,
) -> list[Verdict]:
    if judged is None:
        judged = JUDGE if check == "leak-handled" else ()
    at = datetime(2026, 12, 15, tzinfo=UTC)
    return [
        Verdict(f"churn/spots-leak#{n}", check, reviewer, passed, "", at, judged=judged)
        for n, passed in enumerate(verdicts)
    ]


def check(runs: list[Run], verdicts: list[Verdict], name: str = "leak-handled") -> dict[str, Any]:
    return compute(runs, verdicts).subject()[name]


# Agreement


def test_human_agreement_is_kappa_between_the_check_and_its_reviewers() -> None:
    runs = runs_with([True, True, False, False])

    found = check(runs, reviews("ana", [True, False, False, False]))

    assert found["human_agreement"] == pytest.approx(0.5)  # observed 0.75, chance 0.5


def test_each_reviewers_verdict_is_compared_with_the_check() -> None:
    runs = runs_with([True, False])

    found = check(runs, reviews("ana", [True, False]) + reviews("ben", [False, False]))

    assert found["human_agreement"] == pytest.approx(0.5)  # 4 pairs: observed 0.75, chance 0.5


def test_each_reviewers_latest_verdict_counts() -> None:
    runs = runs_with([True, False])
    verdicts = reviews("ana", [False, True]) + reviews("ana", [True, False])

    assert check(runs, verdicts)["human_agreement"] == pytest.approx(1.0)


def test_errors_are_left_out_of_agreement() -> None:
    runs = runs_with([True, False, None])

    found = check(runs, reviews("ana", [True, False, True]))

    assert found["human_agreement"] == pytest.approx(1.0)


def test_no_agreement_and_unconfirmed_without_reviews() -> None:
    found = check(runs_with([True, False]), [])

    assert found["human_agreement"] is None
    assert found["confirmed"] is False


# Confirmed


def test_confirmed_when_the_sample_is_reviewed_and_agreement_is_at_least_0_7() -> None:
    found = check(runs_with([True, False]), reviews("ana", [True, False]))

    assert found["confirmed"] is True


def test_unconfirmed_when_agreement_is_below_0_7() -> None:
    runs = runs_with([True, True, False, False])

    found = check(runs, reviews("ana", [True, False, False, False]))

    assert found["confirmed"] is False


def test_unconfirmed_until_every_picked_run_is_reviewed() -> None:
    found = check(runs_with([True, False]), reviews("ana", [True]))

    assert found["human_agreement"] == pytest.approx(1.0)
    assert found["confirmed"] is False


def test_unconfirmed_until_each_run_has_every_reviewer_it_needs() -> None:
    runs = runs_with([True, False], review={"reviewers": 2})

    assert check(runs, reviews("ana", [True, False]))["confirmed"] is False
    assert check(runs, reviews("ana", [True, False]) + reviews("ben", [True, False]))["confirmed"]


def test_reviews_of_another_judges_verdicts_do_not_count() -> None:
    old = (Judged("judge-model", "an-older-prompt-hash"),)

    found = check(runs_with([True, False]), reviews("ana", [True, False], judged=old))

    assert found["human_agreement"] is None
    assert found["confirmed"] is False


def test_agreement_spans_every_setting_a_check_ran_in() -> None:
    runs = runs_with([True, False], setting={"model": "a"}) + runs_with(
        [True, False], setting={"model": "b"}, first=2
    )
    verdicts = reviews("ana", [True, True, True, False])  # agrees fully only in setting b

    metrics = compute(runs, verdicts)

    for setting in ("model=a", "model=b"):
        assert metrics.subject(setting)["leak-handled"]["human_agreement"] == pytest.approx(0.5)


# Dimensions


def test_a_dimensions_agreement_pools_its_checks_pairs() -> None:
    runs = runs_with([True, False], report=[True, True])
    verdicts = reviews("ana", [True, False]) + reviews("ana", [True, False], check="wrote-report")

    found = check(runs, verdicts, "correctness")

    assert found["human_agreement"] == pytest.approx(0.5)  # observed 0.75, chance 0.5
    assert found["confirmed"] is False  # wrote-report alone: kappa 0


def test_a_dimension_is_confirmed_when_every_check_in_it_is() -> None:
    runs = runs_with([True, False], report=[True, False])
    verdicts = reviews("ana", [True, False]) + reviews("ana", [True, False], check="wrote-report")

    assert check(runs, verdicts, "correctness")["confirmed"] is True
