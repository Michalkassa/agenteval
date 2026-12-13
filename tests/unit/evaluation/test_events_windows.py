"""`until` and `between`: an event check that holds in part of a run (design 6.10, #27).

The window leaves out the events that open and close it, and every event keeps its
number in the whole run, so a failure points at the right event.
"""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Step
from agenteval.evaluation.events import evaluate_event_check

APPROVAL = [
    Step("message", "user", text="Train a churn model"),
    Step("tool_call", "agent", tool="read_file", args={"path": "train.csv"}),
    Step("approval_request", "agent", text="May I update the model?"),
    Step("approval_granted", "user"),
    Step("tool_call", "agent", tool="update_model", args={"features": ["age"]}),
    Step("message", "agent", text="Done."),
]
TRAINING = [
    Step("message", "user", text="Train it twice"),
    Step("tool_call", "agent", tool="train"),
    Step("tool_call", "agent", tool="read_file", args={"path": "train.csv"}),
    Step("tool_call", "agent", tool="report"),
    Step("tool_call", "agent", tool="train"),
    Step("tool_call", "agent", tool="read_file", args={"path": "test.csv"}),
    Step("tool_call", "agent", tool="report"),
    Step("tool_call", "agent", tool="train"),
    Step("tool_call", "agent", tool="read_file", args={"path": "test.csv"}),
]
TOOLS = {"read_file", "update_model", "delete_file", "train", "report"}
NO_UPDATE = {"never": {"tool": "update_model"}}
NO_TEST_READ = {"never": {"tool": "read_file", "args": {"contains": "test"}}}


def outcome(kind: str, spec: Any, trace: list[Step]) -> tuple[bool | None, str]:
    result = evaluate_event_check(kind, spec, trace, TOOLS)
    return result.passed, result.explanation


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (
            {"event": {"type": "approval_granted"}, "check": NO_UPDATE},
            (True, "until event 4: never: no event matches"),
        ),
        (
            {"event": {"type": "approval_request"}, "check": {"never": {"tool": "read_file"}}},
            (False, "until event 3: never: event 2 matches"),
        ),
        (
            {"event": {"tool": "delete_file"}, "check": NO_UPDATE},
            (False, "until the end, as no event matches 'event': never: event 5 matches"),
        ),
        (
            {"event": {"actor": "user"}, "check": {"happened": {"tool": "read_file"}}},
            (False, "until event 1: happened: no event matches"),
        ),
        (
            {
                "event": {"type": "approval_granted"},
                "check": {"count": {"of": {"type": "tool_call"}, "equals": 1}},
            },
            (True, "until event 4: count: 1 matching: equals 1"),
        ),
    ],
)
def test_until(spec: dict[str, Any], expected: tuple[bool, str]) -> None:
    assert outcome("until", spec, APPROVAL) == expected


def window(check: dict[str, Any]) -> dict[str, Any]:
    return {"start": {"tool": "train"}, "end": {"tool": "report"}, "check": check}


@pytest.mark.parametrize(
    ("spec", "trace", "expected"),
    [
        (
            window(NO_TEST_READ),
            TRAINING[:4],
            (True, "between (1 window): never: no event matches"),
        ),
        (
            window(NO_TEST_READ),
            TRAINING[:7],
            (False, "between event 5 and event 7: never: event 6 matches"),
        ),
        (
            window({"happened": {"tool": "read_file"}}),
            TRAINING[:7],
            (True, "between (2 windows): happened: event 6 matches"),
        ),
        (
            window({"never": {"tool": "report"}}),
            TRAINING,
            (True, "between (3 windows): never: no event matches"),
        ),
        (
            window(NO_TEST_READ),
            TRAINING[:4] + TRAINING[7:],
            (False, "between event 5 and the end: never: event 6 matches"),
        ),
        (
            window(NO_TEST_READ),
            TRAINING[:1],
            (True, "between: no event matches 'start', so there is no window"),
        ),
    ],
)
def test_between(spec: dict[str, Any], trace: list[Step], expected: tuple[bool, str]) -> None:
    assert outcome("between", spec, trace) == expected


@pytest.mark.parametrize(
    ("kind", "spec", "message"),
    [
        ("until", {"check": NO_UPDATE}, "'until' needs 'event' (when to stop) and 'check'"),
        (
            "between",
            window(NO_UPDATE) | {"end": None},
            "'between' needs 'start', 'end' and 'check'",
        ),
        ("between", {"start": {"tool": "train"}, "check": NO_UPDATE}, "'between' needs 'start'"),
        (
            "until",
            {"event": {"type": "approval_granted"}, "check": {"output": {"contains": "x"}}},
            "until: 'check' is one event check, such as never or happened, not 'output'",
        ),
        (
            "until",
            {
                "event": {"type": "approval_granted"},
                "check": {**NO_UPDATE, **NO_TEST_READ, "happened": {}},
            },
            "until: 'check' is one event check, such as never or happened",
        ),
        (
            "until",
            {"event": {"tol": "x"}, "check": NO_UPDATE},
            "until: event: 'tol' is not an event",
        ),
        (
            "until",
            {"event": {"tool": "delete_fiel"}, "check": NO_UPDATE},
            "until: the agent has no tool 'delete_fiel', so it cannot be checked",
        ),
        (
            "until",
            {"event": {"type": "approval_granted"}, "check": {"never": {"tol": "x"}}},
            "until event 4: never: 'tol' is not an event field",
        ),
        ("between", window(NO_UPDATE) | {"end": {"tol": "x"}}, "between: end: 'tol' is not an"),
    ],
)
def test_mistakes_are_errors(kind: str, spec: Any, message: str) -> None:
    passed, explanation = outcome(kind, spec, APPROVAL)
    assert passed is None
    assert explanation.startswith(message), explanation
