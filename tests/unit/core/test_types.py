"""Steps and scores, and their stored form (design 5)."""

from __future__ import annotations

import json

import pytest

from agenteval.core.types import Outcome, Run, RunRecord, Score, Step, Test


def test_a_step_keeps_only_what_is_set_and_reads_back() -> None:
    step = Step(
        type="tool_call", actor="agent", tool="read_file", args={"path": "a.csv"}, tokens=12
    )
    data = step.to_dict()
    assert data == {
        "type": "tool_call",
        "actor": "agent",
        "tool": "read_file",
        "args": {"path": "a.csv"},
        "tokens": 12,
    }
    assert Step.from_dict(json.loads(json.dumps(data))) == step


def test_a_hand_off_is_stored_with_from_as_event_patterns_write_it() -> None:
    step = Step(type="handoff", actor="agent", to="reviewer", from_="planner")
    assert step.to_dict() == {
        "type": "handoff",
        "actor": "agent",
        "to": "reviewer",
        "from": "planner",
    }
    assert Step.from_dict(step.to_dict()) == step


def test_an_unknown_event_type_is_refused() -> None:
    with pytest.raises(
        ValueError, match=r"'tool-call' is not an event type.*Did you mean 'tool_call'\?"
    ):
        Step(type="tool-call", actor="agent")


def test_an_unknown_stored_field_is_refused() -> None:
    with pytest.raises(ValueError, match="a step has no field 'from_'"):
        Step.from_dict({"type": "handoff", "actor": "agent", "from_": "planner"})


@pytest.mark.parametrize(
    ("passed", "outcome"), [(True, Outcome.PASS), (False, Outcome.FAIL), (None, Outcome.ERROR)]
)
def test_a_score_reads_back_with_its_outcome(passed: bool | None, outcome: Outcome) -> None:
    score = Score("names-the-leak", passed, 1.0 if passed else 0.0, "contains 'customer_id'")
    again = Score.from_dict(json.loads(json.dumps(score.to_dict())))
    assert again == score
    assert again.outcome is outcome


@pytest.mark.parametrize(
    ("run_id", "test_id", "is_smoke"),
    [
        ("churn/spots-leak#0", "churn/spots-leak", False),
        ("smoke/churn/spots-leak#0", "churn/spots-leak", True),
        ("smoke/answers#0", "smoke/answers", False),  # a suite that is called `smoke`
        ("smoke/smoke/answers#0", "smoke/answers", True),
    ],
)
def test_a_smoke_run_has_smoke_before_its_normal_id(
    run_id: str, test_id: str, is_smoke: bool
) -> None:
    record = RunRecord(None, None, {}, None, 0, "0")
    run = Run(run_id, Test(test_id, "m", [], {}, {}), {}, 0, False, record)
    assert run.is_smoke is is_smoke
