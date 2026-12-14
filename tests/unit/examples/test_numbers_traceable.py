"""The example project's code judge: every number in the answer is in a tool result
(design 5, #56). It is written the way a team writes its own, in the project folder."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from agenteval.core.types import Run, RunRecord, Step, Test
from agenteval.evaluation.evaluator import Evaluator

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "meta-statistician"
QUESTION = "What is the AUC? Use 5 folds."
RESULT = "AUC 0.930 on 1,200 rows"


@pytest.fixture(autouse=True)
def example_on_path(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.syspath_prepend(str(EXAMPLE))  # as the CLI does for the project folder
    yield
    sys.modules.pop("code_judges", None)


def score(answer: str | None) -> tuple[bool | None, str]:
    trace = [
        Step("message", "user", text=QUESTION),
        Step("tool_call", "agent", tool="run_python", args={"code": "fit()"}),
        Step("tool_result", "agent", tool="run_python", result=RESULT),
    ]
    if answer is not None:
        trace.append(Step("message", "agent", text=answer))
    check = {"code_judge": "python:code_judges:NumbersTraceable"}
    test = Test(id="t", message=QUESTION, files=[], context={}, checks={"traced": check})
    run = Run("t#0", test, {}, 0, False, RunRecord(None, None, {}, None, 0, "0"), trace)
    [result] = Evaluator().evaluate_run(run)
    return result.passed, result.explanation


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (
            "The AUC is 0.93 on 1200 rows.",  # compared as numbers: 0.930 and 1,200
            (True, "every number in the answer is in a tool result"),
        ),
        ("The AUC is 0.95 on 1200 rows.", (False, "0.95 is in no tool result")),
        ("AUC 0.95, then 0.97.", (False, "0.95, 0.97 are in no tool result")),
        ("I used 5 folds.", (False, "5 is in no tool result")),  # the user's, not a tool's
        ("The model is good.", (True, "the answer has no numbers")),
        (None, (None, "there is no final answer")),
    ],
)
def test_every_number_in_the_answer_must_be_in_a_tool_result(
    answer: str | None, expected: tuple[bool | None, str]
) -> None:
    assert score(answer) == expected
