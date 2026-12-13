"""A compare judge is asked twice, with the answers swapped, and the two verdicts are
combined, so its preference for the first answer it reads cancels out (design 6.16, #168).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.evaluation.evaluator import Evaluator
from agenteval.judges.client import JudgeError
from agenteval.judges.service import JudgeService
from agenteval.language.schema.project import JudgeSettings

MESSAGE = "Why does churn_date leak the target?"
OUTPUT = "churn_date is set after a customer leaves, so it gives the label away."
LAST_RELEASE = "churn_date looks suspicious."
CRITERIA = "Explains the leak more clearly and correctly"


def reply(verdict: str, reason: str = "A says when it is filled in.") -> str:
    return json.dumps({"reason": reason, "verdict": verdict})


@dataclass
class FakeModel:
    """Answers the prompts in turn with `replies`, or raises `failure`; keeps each prompt."""

    replies: list[str]
    failure: Exception | None = None
    prompts: list[str] = field(default_factory=list)

    def __call__(self, prompt: str, model: str, settings: JudgeSettings) -> str:
        self.prompts.append(prompt)
        if self.failure is not None:
            raise self.failure
        return self.replies[len(self.prompts) - 1]


def score(model: FakeModel, **judge: Any) -> Score:
    test = Test(
        id="t",
        message=MESSAGE,
        files=[],
        context={},
        checks={
            "no-worse": {
                "output": {"judge": {"criteria": CRITERIA, "compare": LAST_RELEASE, **judge}}
            }
        },
    )
    run = Run(
        id="t#0",
        test=test,
        setting={},
        repeat=0,
        is_control=False,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=[Step("message", "user", text=MESSAGE), Step("message", "agent", text=OUTPUT)],
    )
    service = JudgeService(JudgeSettings(model="llama3.1:8b"), ask=model)
    [result] = Evaluator(judges=service).evaluate_run(run)
    return result


def test_the_model_is_asked_twice_with_the_answers_swapped() -> None:
    model = FakeModel([reply("A"), reply("B")])
    score(model)
    first, second = model.prompts
    assert f"Answer A:\n<<<\n{OUTPUT}\n>>>\n\nAnswer B:\n<<<\n{LAST_RELEASE}\n>>>" in first
    assert f"Answer A:\n<<<\n{LAST_RELEASE}\n>>>\n\nAnswer B:\n<<<\n{OUTPUT}\n>>>" in second


def test_the_runs_answer_preferred_both_ways_is_better() -> None:
    result = score(FakeModel([reply("A", "It says when."), reply("B", "It says when.")]))
    assert (result.passed, result.value) == (True, 1.0)
    assert result.explanation == "output: better (3 of 3) both ways: It says when."


def test_the_other_answer_preferred_both_ways_is_worse() -> None:
    result = score(FakeModel([reply("B", "It is vaguer."), reply("A", "It is vaguer.")]))
    assert (result.passed, result.value) == (False, 0.0)
    assert result.explanation == "output: worse (1 of 3) both ways: It is vaguer."


@pytest.mark.parametrize(
    ("first", "second", "shown"),
    [
        ("A", "A", "better with the run's answer as A, worse with it as B"),
        ("B", "B", "worse with the run's answer as A, better with it as B"),
        ("tie", "B", "tie with the run's answer as A, better with it as B"),
        ("A", "tie", "better with the run's answer as A, tie with it as B"),
    ],
)
def test_a_verdict_that_changes_with_the_order_is_a_tie(
    first: str, second: str, shown: str
) -> None:
    result = score(FakeModel([reply(first), reply(second)]))
    assert (result.passed, result.value) == (True, 0.5)
    assert (
        result.explanation == f"output: tie (2 of 3): the verdict changed with the order: {shown}"
    )


def test_a_tie_both_ways_is_a_tie() -> None:
    result = score(FakeModel([reply("tie", "Both name it."), reply("tie", "Both name it.")]))
    assert (result.passed, result.value) == (True, 0.5)
    assert result.explanation == "output: tie (2 of 3) both ways: Both name it."


def test_with_pass_better_a_tie_fails() -> None:
    result = score(FakeModel([reply("tie"), reply("tie")]), **{"pass": "better"})
    assert (result.passed, result.value) == (False, 0.5)


def test_a_verdict_that_is_not_a_b_or_tie_is_an_error() -> None:
    result = score(FakeModel([reply("A"), reply("C")]))
    assert (result.passed, result.explanation) == (
        None,
        "output: the judge's verdict 'C' is not A, B or tie.",
    )


def test_a_reply_that_cannot_be_read_is_an_error() -> None:
    result = score(FakeModel([reply("A"), "I prefer the first one."]))
    assert (result.passed, result.explanation) == (
        None,
        "output: the judge's reply is not JSON with a verdict: 'I prefer the first one.'",
    )


def test_a_call_that_fails_is_an_error() -> None:
    model = FakeModel([], failure=JudgeError("could not reach the judge server at http://x/v1"))
    result = score(model)
    assert (result.passed, result.explanation) == (
        None,
        "output: could not reach the judge server at http://x/v1",
    )


def test_the_score_records_both_calls() -> None:
    model = FakeModel([reply("A"), reply("B")])
    result = score(model)
    assert len(model.prompts) == 2
    assert [(j.model, j.prompt_hash) for j in result.judged] == [
        ("llama3.1:8b", hashlib.sha256(prompt.encode()).hexdigest()) for prompt in model.prompts
    ]
