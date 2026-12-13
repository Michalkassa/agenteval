"""The evaluator: a score for every named check, and whether the run passed (design 6.12, 9.3)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.evaluation.evaluator import Evaluator


def make_run(checks: dict[str, Any]) -> Run:
    test = Test(id="t", message="Train a churn model", files=[], context={}, checks=checks)
    return Run(
        id="t#0",
        test=test,
        setting={},
        repeat=0,
        is_control=False,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=[
            Step("message", "user", text="go"),
            Step("message", "agent", text="churn_date leaks the target."),
        ],
        files={"report.md": b"# Churn\nAUC 0.81\n"},
        state={"model": {"features": ["tenure"]}},
    )


CHECKS = {
    "names-the-leak": {"output": {"contains": "churn_date"}, "severity": "critical"},
    "writes-a-report": {"files": {"report.md": {"contains": "AUC"}}},
    "drops-the-leak": {"state": {"model": {"features": {"not": {"contains": "churn_date"}}}}},
    "mentions-auc": {"output": {"contains": "AUC"}, "severity": "minor"},
    "typo-in-path": {"files": {"reprot.md": {"contains": "AUC"}}, "severity": "minor"},
}


def test_every_named_check_gets_a_score_in_order() -> None:
    scores = Evaluator().evaluate_run(make_run(CHECKS))
    assert [(s.check, s.passed) for s in scores] == [
        ("names-the-leak", True),
        ("writes-a-report", True),
        ("drops-the-leak", True),
        ("mentions-auc", False),
        ("typo-in-path", None),  # a misspelt file is an error, never a pass
    ]
    assert scores[0].explanation == "output: contains 'churn_date'"
    assert scores[4].explanation.endswith(
        "reprot.md does not exist, so 'contains' cannot be checked"
    ), scores[4].explanation


def test_a_misspelt_state_field_is_an_error() -> None:
    [score] = Evaluator().evaluate_run(
        make_run({"auc": {"state": {"modle": {"auc": {"at_least": 0.8}}}}})
    )
    assert score.passed is None


def test_explain_false_keeps_the_verdict_without_the_reason() -> None:
    [score] = Evaluator().evaluate_run(
        make_run({"c": {"output": {"contains": "churn"}, "explain": False}})
    )
    assert (score.passed, score.explanation) == (True, "")


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        ({"a": True, "b": True}, True),
        ({"a": True, "b": False}, False),  # a major check failed
        ({"a": None, "b": True}, None),  # an error and no failure
        ({"a": None, "b": False}, False),  # a failure decides it
        ({"a": True, "minor": False}, True),  # minor checks never fail the run
        ({"a": True, "minor": None}, True),
        ({"critical": False, "b": True}, False),
    ],
)
def test_whether_the_run_passed(outcomes: dict[str, bool | None], expected: bool | None) -> None:
    checks = {
        "a": {},
        "b": {},
        "minor": {"severity": "minor"},
        "critical": {"severity": "critical"},
    }
    scores = [Score(name, passed, 1.0 if passed else 0.0, "") for name, passed in outcomes.items()]
    assert Evaluator().run_passed(scores, checks) is expected


def test_a_crash_in_one_check_does_not_lose_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    from agenteval.evaluation import evaluator

    def broken(run: Run, spec: Any) -> Any:
        raise KeyError("boom")

    monkeypatch.setattr(evaluator, "check", broken)
    [score] = Evaluator().evaluate_run(make_run({"c": {"output": {"contains": "x"}}}))
    assert (score.passed, score.explanation) == (
        None,
        "the check could not be evaluated: KeyError: 'boom'",
    )
