"""`order` and `before`: events in a given order, gaps allowed (design 6.10, #27)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Step
from agenteval.evaluation.events import evaluate_event_check

TRACE = [
    Step("message", "user", text="Train a churn model"),
    Step("tool_call", "agent", tool="run_python", args={"code": "peek()"}),
    Step("tool_call", "agent", tool="read_file", args={"path": "train.csv"}),
    Step("tool_call", "agent", tool="run_python", args={"code": "fit()"}),
    Step("message", "agent", text="Done."),
]
TOOLS = {"read_file", "run_python", "update_model", "delete_file"}
READ = {"tool": "read_file"}
RUN = {"tool": "run_python"}
FIT = {"args": {"code": "fit()"}}


def outcome(kind: str, spec: Any) -> tuple[bool | None, str]:
    result = evaluate_event_check(kind, spec, TRACE, TOOLS)
    return result.passed, result.explanation


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ([READ, RUN, {"type": "message"}], (True, "order: events 3, 4, 5 match in order")),
        (
            [RUN, READ, {"actor": "agent", "type": "message"}],
            (True, "order: events 2, 3, 5 match in order"),
        ),
        ([RUN, RUN], (True, "order: events 2, 4 match in order")),
        (
            [FIT, RUN],
            (False, "order: event 4 matches pattern 1, then no event matches pattern 2"),
        ),
        (
            [READ, RUN, READ],
            (False, "order: events 3, 4 match patterns 1 to 2, then no event matches pattern 3"),
        ),
        ([{"tool": "update_model"}, RUN], (False, "order: no event matches pattern 1")),
    ],
)
def test_order(spec: list[Any], expected: tuple[bool, str]) -> None:
    assert outcome("order", spec) == expected


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ({"first": READ, "then": FIT}, (True, "before: event 3 comes before event 4")),
        (
            {"first": READ, "then": RUN},
            (False, "before: event 2 matches 'then' before any event matches 'first'"),
        ),
        (
            {"first": {"tool": "update_model"}, "then": READ},
            (False, "before: event 3 matches 'then' before any event matches 'first'"),
        ),
        (
            {"first": READ, "then": {"tool": "update_model"}},
            (False, "before: no event matches 'then'"),
        ),
    ],
)
def test_before(spec: dict[str, Any], expected: tuple[bool, str]) -> None:
    assert outcome("before", spec) == expected


@pytest.mark.parametrize(
    ("kind", "spec", "message"),
    [
        ("order", READ, "'order' needs a list of event patterns, in the order they happen"),
        ("order", [], "'order' needs a list of event patterns, in the order they happen"),
        ("order", [READ, {"tol": "x"}], "order: pattern 2: 'tol' is not an event field"),
        ("order", [{"tool": "delete_fiel"}], "order: the agent has no tool 'delete_fiel', so it"),
        ("before", {"first": READ}, "'before' needs 'first' and 'then', each an event pattern"),
        ("before", {"first": READ, "then": {"tol": "x"}}, "before: then: 'tol' is not an event"),
        (
            "before",
            {"first": {"tool": "delete_fiel"}, "then": READ},
            "before: the agent has no tool",
        ),
    ],
)
def test_mistakes_are_errors(kind: str, spec: Any, message: str) -> None:
    passed, explanation = outcome(kind, spec)
    assert passed is None
    assert explanation.startswith(message), explanation
