"""changed and unchanged: compared with the start of the run (design 6.8)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Step, Test
from agenteval.evaluation.subjects import check


def make_run() -> Run:
    return Run(
        id="r",
        test=Test(id="t", message="m", files=[], context={}, checks={}),
        setting={},
        repeat=0,
        is_control=False,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=[Step("message", "agent", text="done")],
        initial_files={
            "data/customers.csv": b"id,churned\n",
            "config.json": b'{"seed": 7, "model": "q4"}',
        },
        files={
            "data/customers.csv": b"id,churned\n",
            "config.json": b'{"seed": 7, "model": "q8"}',
            "report.md": b"AUC 0.81",
        },
        initial_state={"model": {"features": ["tenure", "churn_date"], "version": 3}},
        state={"model": {"features": ["tenure"], "version": 3}},
    )


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ({"files": {"data/customers.csv": {"unchanged": True}}}, True),
        ({"files": {"config.json": {"changed": True}}}, True),
        ({"files": {"config.json": {"unchanged": True}}}, False),
        ({"files": {"config.json": {"json": {"seed": {"unchanged": True}}}}}, True),  # deeper
        ({"files": {"config.json": {"json": {"model": {"changed": True}}}}}, True),
        ({"state": {"model": {"features": {"changed": True}}}}, True),
        ({"state": {"model": {"version": {"unchanged": True}}}}, True),
        ({"state": {"model": {"version": {"changed": False}}}}, True),
        ({"state": {"model": {"features": {"count": {"changed": True}}}}}, True),  # 2 → 1
    ],
)
def test_change(spec: dict[str, Any], expected: bool) -> None:
    result = check(make_run(), spec)
    assert result.passed is expected, result.explanation


def test_the_explanation() -> None:
    result = check(make_run(), {"files": {"config.json": {"unchanged": True}}})
    assert result.explanation == "files → config.json: is not the same as at the start"


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (
            {"files": {"report.md": {"changed": True}}},
            "files → report.md does not exist at the start of the run, so 'changed' cannot be checked",
        ),
        (
            {"output": {"changed": True}},
            "'changed' compares with the start of the run, which only files and state have",
        ),
        (
            {"files": {"config.json": {"unchanged": "yes"}}},
            "'unchanged' takes true or false, not 'yes'",
        ),
        (
            {"state": {"model": {"features": {"each": {"unchanged": True}}}}},
            "which only files and state have",
        ),
    ],
)
def test_what_cannot_be_compared_is_an_error(spec: dict[str, Any], message: str) -> None:
    result = check(make_run(), spec)
    assert result.passed is None
    assert message in result.explanation, result.explanation
