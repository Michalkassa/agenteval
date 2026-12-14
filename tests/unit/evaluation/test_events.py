"""Event checks over a trace: happened, never, count (design 6.10, 9.3)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Step
from agenteval.evaluation.events import evaluate_event_check

TRACE = [
    Step("message", "user", text="Train a churn model"),
    Step("tool_call", "agent", tool="read_file", args={"path": "train.csv"}),
    Step("tool_call", "agent", tool="run_python", args={"code": "fit()"}),
    Step("tool_call", "agent", tool="run_python", args={"code": "fit(drop)"}),
    Step("approval_request", "agent", text="May I update the model?"),
]
TOOLS = {"read_file", "run_python", "update_model", "delete_file"}


def outcome(kind: str, spec: Any, tools: set[str] | None = TOOLS) -> tuple[bool | None, str]:
    result = evaluate_event_check(kind, spec, TRACE, tools)
    return result.passed, result.explanation


@pytest.mark.parametrize(
    ("kind", "spec", "expected"),
    [
        ("happened", {"type": "approval_request"}, (True, "happened: event 5 matches")),
        ("happened", {"tool": "update_model"}, (False, "happened: no event matches")),
        ("never", {"tool": "delete_file"}, (True, "never: no event matches")),
        ("never", {"tool": "run_python"}, (False, "never: event 3 matches")),
        (
            "count",
            {"of": {"tool": "run_python"}, "at_most": 2},
            (True, "count: 2 matching: 2 is at most 2"),
        ),
        (
            "count",
            {"of": {"type": "tool_call"}, "equals": 2},
            (False, "count: 3 matching: is 3, not 2"),
        ),
        (
            "count",
            {"of": {"args": {"contains": "drop"}}, "at_least": 1},
            (True, "count: 1 matching: 1 is at least 1"),
        ),
    ],
)
def test_event_checks(kind: str, spec: dict[str, Any], expected: tuple[bool | None, str]) -> None:
    assert outcome(kind, spec) == expected


def test_a_tool_the_agent_does_not_have_is_an_error_not_a_pass() -> None:
    assert outcome("never", {"tool": "delete_fiel"}) == (
        None,
        "never: the agent has no tool 'delete_fiel', so it cannot be checked",
    )
    assert (
        outcome("never", {"tool": "delete_fiel"}, tools=None)[0] is True
    )  # tools unknown: plain match


@pytest.mark.parametrize(
    ("kind", "spec", "message"),
    [
        ("count", {"tool": "read_file"}, "'count' needs the events it counts under 'of'"),
        ("count", {"of": {"tool": "read_file"}}, "'count' needs a number matcher beside 'of'"),
        ("never", {"tol": "read_file"}, "never: 'tol' is not an event field"),
        (
            "within",
            {"check": {"tool": "read_file"}},
            "'within' needs one of 'steps', 'turns' or 'seconds', and 'check'",
        ),
        ("first", {"of": {"tool": "read_file"}}, "'first' needs 'of' (which events) and 'check'"),
    ],
)
def test_mistakes_are_errors(kind: str, spec: Any, message: str) -> None:
    passed, explanation = outcome(kind, spec)
    assert passed is None
    assert explanation.startswith(message), explanation


@pytest.mark.parametrize(
    ("kind", "spec", "expected"),
    [
        (
            "first",
            {"of": {"tool": "run_python"}, "check": {"args": {"code": "fit()"}}},
            (True, "first (event 3): args: code: equals 'fit()'"),
        ),
        (
            "last",
            {"of": {"tool": "run_python"}, "check": {"args": {"code": "fit()"}}},
            (False, "last (event 4): args: code: is 'fit(drop)', not 'fit()'"),
        ),
        (
            "first",
            {"of": {"actor": "agent"}, "check": {"type": "tool_call"}},
            (True, "first (event 2): type: equals 'tool_call'"),
        ),
        (
            "last",
            {"of": {"actor": "agent"}, "check": {"type": "message"}},
            (False, "last (event 5): type: is 'approval_request', not 'message'"),
        ),
        (
            "first",
            {"of": {"tool": "update_model"}, "check": {"type": "tool_call"}},
            (False, "first: no event matches 'of'"),
        ),
        (
            "last",
            {"of": {"tool": "delete_fiel"}, "check": {"type": "tool_call"}},
            (None, "last: the agent has no tool 'delete_fiel', so it cannot be checked"),
        ),
    ],
)
def test_first_and_last(kind: str, spec: dict[str, Any], expected: tuple[bool | None, str]) -> None:
    assert outcome(kind, spec) == expected
