"""Matchers whose value is another subject: found_in, gap_to, ratio_to (design 6.8)."""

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
        trace=[
            Step("tool_call", "agent", tool="run_python", args={"code": "fit()"}),
            Step(
                "tool_result", "agent", tool="run_python", result="success", text="auc=0.81 n=1200"
            ),
            Step("message", "agent", text='{"auc": 0.81, "n": 1200, "lift": 3.1}'),
        ],
        files={"report.md": b"AUC 0.81 on 1200 customers"},
        state={"model": {"auc": 0.84, "baseline": 0.5}},
    )


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        # numbers-from-tools (6.8): every number in the answer came from a tool
        (
            {"output": {"json": {"auc": {"found_in": {"tools": "text"}}}}},
            (True, "0.81 is found in it"),
        ),
        (
            {"output": {"json": {"n": {"found_in": {"files": "report.md"}}}}},
            (True, "1200 is found in it"),
        ),
        (
            {"output": {"json": {"lift": {"found_in": {"tools": "text"}}}}},
            (False, "3.1 is not found in it"),
        ),
        # gap_to: the other minus this; ratio_to: this divided by the other
        (
            {"output": {"json": {"auc": {"gap_to": {"state": {"model": "auc"}}, "at_most": 0.05}}}},
            (True, "gap 0.03"),
        ),
        (
            {"output": {"json": {"auc": {"gap_to": {"state": {"model": "auc"}}, "at_most": 0.01}}}},
            (False, "gap 0.03"),
        ),
        (
            {
                "state": {
                    "model": {
                        "auc": {"ratio_to": {"state": {"model": "baseline"}}, "at_least": 1.5}
                    }
                }
            },
            (True, "ratio 1.68"),
        ),
    ],
)
def test_cross_subject(spec: dict[str, Any], expected: tuple[bool, str]) -> None:
    result = check(make_run(), spec)
    assert result.passed is expected[0], result.explanation
    assert expected[1] in result.explanation, result.explanation


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (
            {"output": {"json": {"auc": {"found_in": {"files": "reprot.md"}}}}},
            "files → reprot.md does not exist, so 'found_in' cannot be checked",
        ),
        (
            {"output": {"json": {"auc": {"gap_to": {"state": {"modle": "auc"}}, "at_most": 0.1}}}},
            "state → modle does not exist, so 'gap_to' cannot be checked",
        ),
        (
            {"output": {"json": {"auc": {"gap_to": {"state": {"model": "auc"}}}}}},
            "'gap_to' needs a number matcher beside it",
        ),
        (
            {"output": {"gap_to": {"state": {"model": "auc"}}, "at_most": 0.1}},
            "'gap_to' compares numbers",
        ),
        (
            {"output": {"json": {"auc": {"ratio_to": {"usage": "nothing"}, "at_least": 1}}}},
            "usage → nothing does not exist",
        ),
    ],
)
def test_a_missing_other_subject_is_an_error(spec: dict[str, Any], message: str) -> None:
    result = check(make_run(), spec)
    assert result.passed is None
    assert message in result.explanation, result.explanation


def test_a_field_named_like_a_modifier_is_still_checked() -> None:
    # `model` is also judge's modifier; it used to be skipped, so this passed with "nothing to check"
    result = check(make_run(), {"state": {"model": {"auc": {"at_least": 0.9}}}})
    assert (result.passed, result.explanation) == (
        False,
        "state: model: auc: 0.84 is not at least 0.9",
    )


@pytest.mark.parametrize(
    ("answer", "passed"), [("AUC 0.81 on 1200 rows", True), ("AUC 0.91 on 1200 rows", False)]
)
def test_numbers_from_tools_as_the_design_writes_it(answer: str, passed: bool) -> None:
    run = make_run()
    run.trace[-1].text = answer
    spec = {"output": {"numbers": {"each": {"found_in": {"tools": "text"}}}}}
    assert check(run, spec).passed is passed
