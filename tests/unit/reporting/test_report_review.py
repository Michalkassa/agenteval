"""Human review in report.md (design 8): agreement between reviewers, and review status."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.reporting.markdown import build
from agenteval.review.store import Verdict, save
from agenteval.traces.store import ResultsStore

MADE = datetime(2026, 12, 15, 21, 30, tzinfo=UTC)  # when the results folder was made


def results_with(
    tmp_path: Path, runs: int, review: dict[str, Any] | None = None, made: bool = True
) -> Path:
    """`runs` runs of one test with one check, `leak-handled`, picked on every run."""
    check: dict[str, Any] = {"output": {}}
    test = Test(
        "churn/spots-leak",
        "m",
        [],
        {},
        {"leak-handled": check},
        review={"sample": 1, **(review or {})},
    )
    if made:
        store = ResultsStore.create(tmp_path, "careful", clock=lambda: MADE)
    else:  # a results folder from before the time it was made was recorded
        (tmp_path / "old").mkdir()
        store = ResultsStore(tmp_path / "old")
    for n in range(runs):
        record = RunRecord(None, None, {}, None, n, "0")
        score = Score("leak-handled", True, 1.0, "")
        store.save_run(Run(f"churn/spots-leak#{n}", test, {}, n, False, record, scores=[score]))
    return store.root


def judge(results: Path, reviewer: str, verdicts: list[bool], check: str = "leak-handled") -> None:
    for n, passed in enumerate(verdicts):
        save(results, Verdict(f"churn/spots-leak#{n}", check, reviewer, passed, "", MADE))


def report(results: Path, hours: float = 1) -> str:
    return build(results, now=MADE + timedelta(hours=hours)).read_text(encoding="utf-8")


def row(text: str, check: str, heading: str) -> str:
    """The table row for `check` in the section under `heading`."""
    section = text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    [found] = [line for line in section.splitlines() if line.startswith(f"| {check} |")]
    return found


# Agreement between reviewers


def test_no_agreement_section_when_no_check_has_two_reviewers(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2)
    judge(results, "ana", [True, True])

    assert "## Reviewer agreement" not in report(results)


def test_agreement_gives_runs_judged_twice_share_agreed_and_kappa(tmp_path: Path) -> None:
    results = results_with(tmp_path, 4, {"reviewers": 2})
    judge(results, "ana", [True, True, False, False])
    judge(results, "ben", [True, False, False, False])

    found = row(report(results), "leak-handled", "Reviewer agreement")

    assert found == "| leak-handled | 4 | 75% | 0.50 |"  # chance 0.5, observed 0.75


def test_full_agreement_is_kappa_one(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2, {"reviewers": 2})
    judge(results, "ana", [True, False])
    judge(results, "ben", [True, False])

    assert (
        row(report(results), "leak-handled", "Reviewer agreement")
        == "| leak-handled | 2 | 100% | 1.00 |"
    )


def test_with_three_reviewers_kappa_is_the_mean_over_pairs(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2, {"reviewers": 3})
    judge(results, "ana", [True, False])
    judge(results, "ben", [True, False])
    judge(results, "cy", [True, True])

    found = row(report(results), "leak-handled", "Reviewer agreement")

    assert found == "| leak-handled | 2 | 50% | 0.33 |"  # pairs: 1, 0, 0


def test_agreement_uses_each_reviewers_latest_verdict(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2, {"reviewers": 2})
    judge(results, "ana", [False, False])
    judge(results, "ana", [True, False])  # changed their mind on the first run
    judge(results, "ben", [True, False])

    assert (
        row(report(results), "leak-handled", "Reviewer agreement")
        == "| leak-handled | 2 | 100% | 1.00 |"
    )


# Review status and the deadline


def test_a_check_with_every_picked_run_reviewed_is_reviewed(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2)
    judge(results, "ana", [True, True])

    assert (
        row(report(results), "leak-handled", "Human review")
        == "| leak-handled | 2 of 2 runs | reviewed |"
    )


def test_before_the_deadline_a_check_is_under_review_until_it(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2)
    judge(results, "ana", [True])

    found = row(report(results, hours=47), "leak-handled", "Human review")

    assert found == "| leak-handled | 1 of 2 runs | under review until 2026-12-17 21:30 UTC |"


def test_after_the_deadline_a_check_not_fully_reviewed_is_unconfirmed(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2)
    judge(results, "ana", [True])

    found = row(report(results, hours=49), "leak-handled", "Human review")

    assert found == (
        "| leak-handled | 1 of 2 runs | unconfirmed: not reviewed by the deadline "
        "(2026-12-17 21:30 UTC) |"
    )


def test_a_run_counts_as_reviewed_once_it_has_every_reviewer_it_needs(tmp_path: Path) -> None:
    results = results_with(tmp_path, 2, {"reviewers": 2})
    judge(results, "ana", [True, True])
    judge(results, "ben", [True])

    assert "| leak-handled | 1 of 2 runs |" in row(report(results), "leak-handled", "Human review")


def test_the_deadline_comes_from_the_review_settings(tmp_path: Path) -> None:
    results = results_with(tmp_path, 1, {"deadline": "30m"})

    found = row(report(results, hours=1), "leak-handled", "Human review")

    assert found.endswith("| unconfirmed: not reviewed by the deadline (2026-12-15 22:00 UTC) |")


def test_results_that_never_recorded_when_they_were_made_have_no_deadline(tmp_path: Path) -> None:
    results = results_with(tmp_path, 1, made=False)

    assert row(report(results, hours=1000), "leak-handled", "Human review") == (
        "| leak-handled | 0 of 1 run | under review |"
    )


def test_no_human_review_section_when_nothing_was_picked(tmp_path: Path) -> None:
    results = results_with(tmp_path, 1, {"sample": 0})

    assert "## Human review" not in report(results)
