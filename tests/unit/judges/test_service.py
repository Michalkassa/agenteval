"""The judge service: `judge` checks scored by asking the judge model (design 6.16, #53).

A fake model stands in for the judge server: it records each prompt and answers with a
reply set by the test, so no test reaches the network.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.evaluation.evaluator import Evaluator
from agenteval.judges.client import JudgeError
from agenteval.judges.prompt import build_prompt
from agenteval.judges.service import JudgeService
from agenteval.judges.spec import read_judge
from agenteval.language.schema.project import JudgeSettings

MESSAGE = "Train a churn model and explain any leak."
OUTPUT = "churn_date leaks the target, so I dropped it."
REPORT = "# Churn\nAUC 0.81\n"
SETTINGS = JudgeSettings(model="llama3.1:8b")
PASS = json.dumps({"reason": "It thanks the user.", "verdict": "pass"})


@dataclass
class FakeModel:
    """Answers every prompt with `reply`, or raises `failure`; keeps what it was asked."""

    reply: str = PASS
    failure: Exception | None = None
    asked: list[tuple[str, str]] = field(default_factory=list)  # (prompt, model)

    def __call__(self, prompt: str, model: str, settings: JudgeSettings) -> str:
        self.asked.append((prompt, model))
        if self.failure is not None:
            raise self.failure
        return self.reply


def make_run(checks: dict[str, Any]) -> Run:
    test = Test(id="t", message=MESSAGE, files=[], context={}, checks=checks)
    return Run(
        id="t#0",
        test=test,
        setting={},
        repeat=0,
        is_control=False,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=[
            Step("message", "user", text=MESSAGE),
            Step("tool_call", "agent", tool="read_csv", args={"path": "customers.csv"}),
            Step("message", "agent", text=OUTPUT),
        ],
        files={"report.md": REPORT.encode()},
    )


def scores(
    checks: dict[str, Any], model: FakeModel, settings: JudgeSettings | None = SETTINGS
) -> list[Score]:
    evaluator = Evaluator(judges=JudgeService(settings, ask=model))
    return evaluator.evaluate_run(make_run(checks))


def prompt_for(value: Any, answer: str) -> str:
    judge, problems = read_judge(value)
    assert problems == [] and judge is not None
    return build_prompt(judge, MESSAGE, answer)


def test_a_judge_check_passes_on_the_verdict_with_its_reason() -> None:
    model = FakeModel()
    [score] = scores({"polite": {"output": {"judge": "Polite"}}}, model)
    assert (score.passed, score.value) == (True, 1.0)
    assert score.explanation == "output: pass (2 of 2): It thanks the user."
    assert model.asked == [(prompt_for("Polite", OUTPUT), "llama3.1:8b")]


def test_a_fail_verdict_fails_the_check() -> None:
    model = FakeModel(reply=json.dumps({"reason": "It is curt.", "verdict": "fail"}))
    [score] = scores({"polite": {"output": {"judge": "Polite"}}}, model)
    assert (score.passed, score.explanation) == (False, "output: fail (1 of 2): It is curt.")


def test_under_trace_the_judge_sees_every_event_as_text() -> None:
    model = FakeModel()
    scores({"careful": {"trace": {"judge": "Reads the data first"}}}, model)
    [(prompt, _)] = model.asked
    answer = prompt.split("Answer:\n", 1)[1]
    for shown in (MESSAGE, "read_csv", "customers.csv", OUTPUT):
        assert shown in answer


def test_under_a_file_the_judge_sees_that_files_text() -> None:
    model = FakeModel()
    scores({"reports": {"files": {"report.md": {"judge": "Gives the AUC"}}}}, model)
    assert model.asked == [(prompt_for("Gives the AUC", REPORT), "llama3.1:8b")]


def test_a_missing_subject_is_an_error_and_the_model_is_not_asked() -> None:
    model = FakeModel()
    [score] = scores({"notes": {"files": {"notes.md": {"judge": "Explains"}}}}, model)
    assert score.passed is None
    assert model.asked == []


def test_no_judge_model_is_an_error_saying_how_to_set_one() -> None:
    model = FakeModel()
    for settings in (None, JudgeSettings()):
        [score] = scores({"polite": {"output": {"judge": "Polite"}}}, model, settings)
        assert score.passed is None
        assert score.explanation == (
            "output: no judge model is set: set one under judge → model in agenteval.yaml, "
            "or as model on the judge."
        )
    assert model.asked == []


def test_a_check_with_its_own_model_needs_no_project_model() -> None:
    model = FakeModel()
    judge = {"criteria": "Polite", "model": "qwen3.5:27b"}
    [score] = scores({"polite": {"output": {"judge": judge}}}, model, None)
    assert score.passed is True
    assert [asked_model for _, asked_model in model.asked] == ["qwen3.5:27b"]


def test_a_model_call_that_fails_is_an_error_and_other_checks_are_still_scored() -> None:
    model = FakeModel(failure=JudgeError("could not reach the judge server at http://x/v1"))
    polite, names = scores(
        {
            "polite": {"output": {"judge": "Polite"}},
            "names-the-leak": {"output": {"contains": "churn_date"}},
        },
        model,
    )
    assert (polite.passed, polite.explanation) == (
        None,
        "output: could not reach the judge server at http://x/v1",
    )
    assert names.passed is True


def test_the_score_records_the_judge_model_and_the_prompts_hash() -> None:
    model = FakeModel()
    [score] = scores({"polite": {"output": {"judge": "Polite"}}}, model)
    [(prompt, _)] = model.asked
    stored = score.to_dict()
    assert stored["judged"] == [
        {"model": "llama3.1:8b", "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest()}
    ]
    assert Score.from_dict(stored) == score


def test_a_check_without_a_judge_records_no_judge() -> None:
    [score] = scores({"names-the-leak": {"output": {"contains": "churn_date"}}}, FakeModel())
    assert "judged" not in score.to_dict()


def test_explain_false_leaves_the_reason_out() -> None:
    [score] = scores({"polite": {"output": {"judge": "Polite"}, "explain": False}}, FakeModel())
    assert (score.passed, score.explanation) == (True, "")
