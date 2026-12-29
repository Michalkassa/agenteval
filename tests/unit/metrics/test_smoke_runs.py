"""Smoke runs count in no result: the full run only starts once they all passed, so
counting them would push pass rates up."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from agenteval.core.types import Run
from agenteval.metrics.coverage import CoverageRow, coverage
from agenteval.metrics.engine import compute
from agenteval.review.store import Verdict
from unit.metrics.test_controls import make_run


def with_id(run_id: str, passed: bool) -> Run:
    return replace(make_run(None, {"leak": passed}), id=run_id)  # a run of test `t`


RUNS = [with_id("smoke/t#0", True), with_id("t#0", True), with_id("t#1", False)]


def test_smoke_runs_do_not_count_in_pass_rates_or_k() -> None:
    leak = compute(RUNS).subject()["leak"]
    assert (leak["runs"], leak["passes"], leak["pass_rate"], leak["k"]) == (2, 1, 0.5, 2)


def test_reviews_of_smoke_runs_do_not_count_in_human_agreement() -> None:
    at = datetime(2026, 12, 29, tzinfo=UTC)
    agreed = {"smoke/t#0": False, "t#0": True, "t#1": False}  # they differ on the smoke run
    verdicts = [Verdict(run, "leak", "ana", passed, "", at) for run, passed in agreed.items()]
    assert compute(RUNS, verdicts).subject()["leak"]["human_agreement"] == 1.0


def test_smoke_runs_do_not_count_in_coverage() -> None:
    assert coverage(RUNS) == [CoverageRow("leak", passed=1, failed=1)]
