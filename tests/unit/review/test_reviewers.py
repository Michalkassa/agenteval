"""Several reviewers per check, first come (design 8): who is still asked to review."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.review.server import to_review
from agenteval.review.store import Verdict, save
from agenteval.traces.store import ResultsStore

CHECKS: dict[str, Any] = {"leak-handled": {"output": {}}, "wrote-report": {"files": {}}}


def results_with(
    tmp_path: Path, review: dict[str, Any], checks: dict[str, Any] | None = None
) -> Path:
    """One run, every check picked for review, with these test-level review settings."""
    checks = checks or CHECKS
    store = ResultsStore.create(tmp_path, "careful")
    test = Test("churn/spots-leak", "m", [], {}, checks, review={"sample": 1, **review})
    record = RunRecord(None, None, {}, None, 0, "0")
    scores = [Score(name, True, 1.0, "") for name in checks]
    store.save_run(Run("churn/spots-leak#0", test, {}, 0, False, record, scores=scores))
    return store.root


def judge(results: Path, reviewer: str, check: str = "leak-handled", passed: bool = True) -> None:
    at = datetime(2026, 12, 15, tzinfo=UTC)
    save(results, Verdict("churn/spots-leak#0", check, reviewer, passed, "", at))


def left_for(results: Path, reviewer: str) -> list[str]:
    return [check for item in to_review(results, reviewer) for check in item.checks]


def test_with_one_reviewer_a_check_judged_by_anyone_is_done(tmp_path: Path) -> None:
    results = results_with(tmp_path, {})
    judge(results, "ben")

    assert left_for(results, "ana") == ["wrote-report"]


def test_with_two_reviewers_a_check_waits_for_a_second_person(tmp_path: Path) -> None:
    results = results_with(tmp_path, {"reviewers": 2})
    judge(results, "ben")

    assert left_for(results, "ana") == ["leak-handled", "wrote-report"]
    judge(results, "ana")
    assert left_for(results, "cy") == ["wrote-report"]


def test_nobody_is_asked_twice_even_when_more_reviewers_are_needed(tmp_path: Path) -> None:
    results = results_with(tmp_path, {"reviewers": 3})
    judge(results, "ana")

    assert left_for(results, "ana") == ["wrote-report"]


def test_a_reviewer_who_changed_their_mind_counts_once(tmp_path: Path) -> None:
    results = results_with(tmp_path, {"reviewers": 2})
    judge(results, "ana", passed=True)
    judge(results, "ana", passed=False)

    assert left_for(results, "ben") == ["leak-handled", "wrote-report"]


def test_a_checks_own_reviewers_setting_applies_to_it_alone(tmp_path: Path) -> None:
    checks = {**CHECKS, "leak-handled": {"output": {}, "review": {"reviewers": 2}}}
    results = results_with(tmp_path, {}, checks)
    judge(results, "ben", "leak-handled")
    judge(results, "ben", "wrote-report")

    assert left_for(results, "ana") == ["leak-handled"]
