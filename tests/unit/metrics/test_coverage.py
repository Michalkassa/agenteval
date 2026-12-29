"""How often each check passed, failed and errored, and which never failed (design 9.4)."""

from __future__ import annotations

import pytest

from agenteval.metrics.coverage import CoverageRow, coverage
from agenteval.metrics.engine import compute
from unit.metrics.test_controls import make_run

Q8 = {"model": "q8"}
RUNS = [
    make_run(None, {"polite": True, "leak": False}),
    make_run("agents/rude", {"cites": True, "polite": False, "leak": None}),
    make_run("agents/rude", {"polite": False}),
    make_run(None, {"leak": True, "polite": True, "short": None}, Q8),
    make_run(None, {"leak": None, "short": True}, Q8),
]


def test_each_check_has_one_row_over_every_setting_in_the_order_first_seen() -> None:
    assert coverage(RUNS) == [
        CoverageRow("polite", passed=2, failed=0, errored=0, control_failed=2),
        CoverageRow("leak", passed=1, failed=1, errored=1, control_failed=0),
        CoverageRow("cites", passed=0, failed=0, errored=0, control_failed=0),
        CoverageRow("short", passed=1, failed=0, errored=1, control_failed=0),
    ]


def test_a_check_never_failed_when_it_failed_on_neither_real_nor_control_runs() -> None:
    # an error is not a failure, so `short` never failed
    assert [row.check for row in coverage(RUNS) if row.never_failed] == ["cites", "short"]


def test_no_runs_have_no_rows() -> None:
    assert coverage([]) == []


@pytest.mark.parametrize("setting", ["default", "model=q8"])
def test_the_metrics_subject_lists_the_checks_that_never_failed_in_every_setting(
    setting: str,
) -> None:
    assert compute(RUNS).subject(setting)["coverage"] == {"never_failed": ["cites", "short"]}


def test_the_metrics_subject_has_an_empty_list_when_every_check_failed_somewhere() -> None:
    runs = [make_run(None, {"leak": False})]
    assert compute(runs).subject()["coverage"] == {"never_failed": []}
