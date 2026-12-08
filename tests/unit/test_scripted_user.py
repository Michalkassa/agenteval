"""The scripted user (design 6.14)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agenteval.core.types import Step, Test
from agenteval.language.loader import load_file
from agenteval.language.schema.user import UserFile
from agenteval.users.scripted import ScriptedUser, ScriptError, user_steps

EXAMPLE = (
    Path(__file__).resolve().parents[2]
    / "examples"
    / "meta-statistician"
    / "users"
    / "scripted-modeller.yaml"
)
TEST = Test(id="t", message="Train a churn model on customers.csv", files=[], context={}, checks={})
ASKS = Step("approval_request", "agent", text="May I drop churn_date from the model?")
ANSWERS = Step("message", "agent", text="churn_date leaks the target.")


def modeller() -> ScriptedUser:
    model = load_file(EXAMPLE).model
    assert isinstance(model, UserFile)
    return ScriptedUser(model)


def test_a_conversation_with_the_example_modeller() -> None:
    user = modeller()
    trace: list[Step] = []
    assert user.next_message(TEST, trace) == "Train a churn model on customers.csv"
    trace += [Step("message", "user", text=TEST.message), ASKS]
    assert user.next_message(TEST, trace) == "approve"  # approve-requests comes first
    trace += [Step("message", "user", text="approve"), ANSWERS]
    assert user.next_message(TEST, trace) == "Use your best judgement."  # otherwise


def test_replies_are_tried_in_order() -> None:
    user = ScriptedUser(
        UserFile.model_validate(
            {
                "user": "u",
                "replies": {
                    "about-leaks": {"when": {"text": {"contains": "leak"}}, "reply": "Drop it."},
                    "anything": {"when": {"actor": "agent"}, "reply": "Go on."},
                },
            }
        )
    )
    first = [Step("message", "user", text="hi")]
    assert user.next_message(TEST, [*first, ANSWERS]) == "Drop it."
    assert user.next_message(TEST, [*first, Step("message", "agent", text="Done.")]) == "Go on."


def test_no_matching_reply_ends_the_run() -> None:
    user = ScriptedUser(
        UserFile.model_validate(
            {
                "user": "u",
                "replies": {"r": {"when": {"type": "approval_request"}, "reply": "approve"}},
            }
        )
    )
    assert user.next_message(TEST, [Step("message", "user", text="hi"), ANSWERS]) is None


def test_max_turns_ends_the_run() -> None:
    user = modeller()  # max_turns: 12
    trace = [Step("message", "user", text="m"), ANSWERS] * 12
    assert user.next_message(TEST, trace) is None
    assert user.next_message(TEST, trace[:-2]) == "Use your best judgement."


def test_the_same_trace_always_gets_the_same_reply() -> None:
    trace = [Step("message", "user", text="hi"), ASKS]
    assert {modeller().next_message(TEST, trace) for _ in range(5)} == {"approve"}


def test_approving_a_request_is_a_trace_event() -> None:
    assert [s.type for s in user_steps("approve", [ASKS])] == ["message", "approval_granted"]
    assert [s.type for s in user_steps("Refuse", [ASKS])] == ["message", "approval_refused"]
    assert [s.type for s in user_steps("approve", [ANSWERS])] == ["message"]  # nothing was asked


def test_a_broken_pattern_says_which_reply() -> None:
    user = ScriptedUser(
        UserFile.model_validate(
            {"user": "u", "replies": {"bad": {"when": {"tol": "x"}, "reply": "r"}}}
        )
    )
    with pytest.raises(ScriptError, match="user u, reply bad: 'tol' is not an event field"):
        user.next_message(TEST, [Step("message", "user", text="hi"), ANSWERS])
