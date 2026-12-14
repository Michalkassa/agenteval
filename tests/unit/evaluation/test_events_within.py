"""`within`: an event check that holds on the start of a run (design 6.10, #27).

The window runs from the first event until so many `steps`, `turns` or `seconds` are
used up. Steps are the events that aren't the user's; a turn is one user message and
everything up to the next one; seconds add up each event's own. Every event keeps its
number in the whole run, so a failure points at the right event.
"""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Step
from agenteval.evaluation.events import evaluate_event_check

RUN = [
    Step("message", "user", text="Clean the data"),  # running seconds: 0
    Step("tool_call", "agent", tool="read_file", args={"path": "data.csv"}, seconds=1.0),  # 1
    Step("tool_result", "agent", tool="read_file", result="success", seconds=0.5),  # 1.5
    Step("message", "agent", text="Which column?", seconds=2.0),  # 3.5
    Step("message", "user", text="age"),  # 3.5
    Step("tool_call", "agent", tool="run_python", args={"code": "fit()"}, seconds=3.0),  # 6.5
    Step("message", "agent", text="Done.", seconds=1.0),  # 7.5
]
TOOLS = {"read_file", "run_python", "delete_file"}
READ = {"happened": {"tool": "read_file"}}
RAN = {"happened": {"tool": "run_python"}}
NO_RUN = {"never": {"tool": "run_python"}}
AGENT_SPOKE = {"happened": {"type": "message", "actor": "agent"}}


def outcome(spec: Any, trace: list[Step] = RUN) -> tuple[bool | None, str]:
    result = evaluate_event_check("within", spec, trace, TOOLS)
    return result.passed, result.explanation


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (
            {"steps": 1, "check": READ},
            (True, "within 1 step (events 1 to 2): happened: event 2 matches"),
        ),
        (
            {"steps": 2, "check": RAN},
            (False, "within 2 steps (events 1 to 3): happened: no event matches"),
        ),
        (  # the user's message (event 5) is not a step
            {"steps": 4, "check": RAN},
            (True, "within 4 steps (events 1 to 6): happened: event 6 matches"),
        ),
        (  # a run shorter than the limit is checked whole
            {"steps": 50, "check": NO_RUN},
            (False, "within 50 steps (events 1 to 7): never: event 6 matches"),
        ),
    ],
)
def test_within_steps(spec: dict[str, Any], expected: tuple[bool, str]) -> None:
    assert outcome(spec) == expected


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        (
            {"turns": 1, "check": NO_RUN},
            (True, "within 1 turn (events 1 to 4): never: no event matches"),
        ),
        (
            {"turns": 2, "check": NO_RUN},
            (False, "within 2 turns (events 1 to 7): never: event 6 matches"),
        ),
    ],
)
def test_within_turns(spec: dict[str, Any], expected: tuple[bool, str]) -> None:
    assert outcome(spec) == expected


@pytest.mark.parametrize(
    ("spec", "trace", "expected"),
    [
        (  # an event that ends exactly on the limit is inside
            {"seconds": 3.5, "check": AGENT_SPOKE},
            RUN,
            (True, "within 3.5 seconds (events 1 to 5): happened: event 4 matches"),
        ),
        (
            {"seconds": 3, "check": AGENT_SPOKE},
            RUN,
            (False, "within 3 seconds (events 1 to 3): happened: no event matches"),
        ),
        (
            {"seconds": 0.5, "check": {"count": {"of": {"type": "tool_call"}, "equals": 0}}},
            RUN,
            (True, "within 0.5 seconds (event 1): count: 0 matching: equals 0"),
        ),
        (  # the first event alone takes longer than the limit
            {"seconds": 0.5, "check": NO_RUN},
            RUN[1:],
            (True, "within 0.5 seconds (no events): never: no event matches"),
        ),
    ],
)
def test_within_seconds(
    spec: dict[str, Any], trace: list[Step], expected: tuple[bool, str]
) -> None:
    assert outcome(spec, trace) == expected


NEEDS = "'within' needs one of 'steps', 'turns' or 'seconds', and 'check'"


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"steps": 2}, NEEDS),
        ({"check": READ}, NEEDS),
        ({"steps": 2, "turns": 1, "check": READ}, NEEDS),
        ({"step": 2, "check": READ}, NEEDS),
        ([{"steps": 2}], NEEDS),
        ({"steps": 0, "check": READ}, "within: 'steps' is a whole number above 0, not 0"),
        ({"turns": 1.5, "check": READ}, "within: 'turns' is a whole number above 0, not 1.5"),
        ({"steps": True, "check": READ}, "within: 'steps' is a whole number above 0, not True"),
        ({"seconds": -1, "check": READ}, "within: 'seconds' is a number above 0, not -1"),
        ({"seconds": "5", "check": READ}, "within: 'seconds' is a number above 0, not '5'"),
        (
            {"steps": 2, "check": {"output": {"contains": "x"}}},
            "within: 'check' is one event check, such as never or happened, not 'output'",
        ),
        (
            {"steps": 2, "check": {**READ, **NO_RUN}},
            "within: 'check' is one event check, such as never or happened",
        ),
        (
            {"steps": 2, "check": {"never": {"tol": "x"}}},
            "within 2 steps (events 1 to 3): never: 'tol' is not an event field",
        ),
        (
            {"steps": 2, "check": {"never": {"tool": "delete_fiel"}}},
            "within 2 steps (events 1 to 3): never: the agent has no tool 'delete_fiel'",
        ),
    ],
)
def test_mistakes_are_errors(spec: Any, message: str) -> None:
    passed, explanation = outcome(spec)
    assert passed is None
    assert explanation.startswith(message), explanation
