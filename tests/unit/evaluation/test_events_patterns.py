"""Event patterns: does one trace event match (design 6.10)?"""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Step
from agenteval.evaluation.events import matches_pattern

READ = Step("tool_call", "agent", tool="read_file", args={"path": "data/test_split.csv"})
HANDOFF = Step("handoff", "agent", to="reviewer", from_="coordinator")
MESSAGE = Step("message", "agent", text="Churn_date leaks the label.")


@pytest.mark.parametrize(
    ("step", "pattern", "expected"),
    [
        (READ, {"tool": "read_file"}, True),
        (READ, {"tool": "write_file"}, False),
        (READ, {"type": "tool_call", "tool": "read_file"}, True),
        (READ, {"type": "tool_call", "tool": "write_file"}, False),  # every field must hold
        (READ, {"tool": {"one_of": ["read_file", "fs_read"]}}, True),
        (READ, {"args": {"contains": "test"}}, True),  # the arguments as text
        (READ, {"args": {"contains": "train"}}, False),
        (READ, {"args": {"path": {"ends_with": ".csv"}}}, True),  # into one argument
        (HANDOFF, {"to": "reviewer", "from": "coordinator"}, True),
        (MESSAGE, {"text": {"contains": "churn_date", "case_sensitive": False}}, True),
        (MESSAGE, {"tool": "read_file"}, False),  # a message has no tool: no match, not an error
        (MESSAGE, {"text": {"not": {"contains": "accuracy"}}}, True),
    ],
)
def test_patterns(step: Step, pattern: dict[str, Any], expected: bool) -> None:
    result = matches_pattern(step, pattern)
    assert result.passed is expected, result.explanation


def test_explanations_name_the_field() -> None:
    assert (
        matches_pattern(READ, {"tool": "write_file"}).explanation
        == "tool: is 'read_file', not 'write_file'"
    )
    assert matches_pattern(MESSAGE, {"tool": "read_file"}).explanation == "tool: the event has none"


@pytest.mark.parametrize(
    ("pattern", "message"),
    [
        (
            {"tol": "read_file"},
            "'tol' is not an event field; the fields are type, actor, tool, args, result, text, to, from. Did you mean 'tool'?",
        ),
        ({"tool": {"matches": "("}}, "tool: the pattern '(' is not valid"),
        ("read_file", "an event pattern needs fields such as type or tool"),
        ({}, "an event pattern needs fields"),
    ],
)
def test_a_pattern_that_cannot_be_decided_is_an_error(pattern: Any, message: str) -> None:
    result = matches_pattern(READ, pattern)
    assert result.passed is None
    assert result.explanation.startswith(message), result.explanation


def test_a_plain_value_inside_args_means_equals() -> None:
    assert matches_pattern(READ, {"args": {"path": "data/test_split.csv"}}).passed is True
    assert matches_pattern(READ, {"args": {"path": "other.csv"}}).passed is False
