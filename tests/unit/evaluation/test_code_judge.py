"""`code_judge`: a check decided by a team's own Python class (design 5, #56).

The class has `judge(run) -> Score`. A check names it by a registered name or by an
entry, `python:module:Class`, and takes its verdict and explanation; the check keeps
its own name. Anything that goes wrong is an error, never a pass or a fail.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.evaluation.evaluator import Evaluator
from agenteval.plugins.registry import register

JUDGES = '''
from agenteval.core.types import Score


class MentionsLeak:
    """Passes when the agent's last message names churn_date."""

    def judge(self, run):
        found = "churn_date" in (run.trace[-1].text or "")
        explanation = "names churn_date" if found else "never names churn_date"
        return Score("its own name", found, 1.0 if found else 0.0, explanation)


class Undecided:
    def judge(self, run):
        return Score("x", None, 0.0, "the report is missing")


class Raises:
    def judge(self, run):
        raise ValueError("boom")


class NotAScore:
    def judge(self, run):
        return "pass"


class NoJudgeMethod:
    pass
'''
LEAK = "python:team_judges:MentionsLeak"
NAMES_IT = "churn_date leaks the target, so I dropped it."
MISSES_IT = "The model is ready."


@register("judge", "mentions_leak")
class MentionsLeakRegistered:
    def judge(self, run: Run) -> Score:
        found = "churn_date" in (run.trace[-1].text or "")
        return Score("x", found, float(found), "registered: names churn_date")


@pytest.fixture(autouse=True)
def team_judges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    (tmp_path / "team_judges.py").write_text(JUDGES)
    monkeypatch.syspath_prepend(str(tmp_path))
    yield
    sys.modules.pop("team_judges", None)


def score(check: dict[str, Any], output: str = NAMES_IT) -> Score:
    test = Test(id="t", message="Why so good?", files=[], context={}, checks={"leak": check})
    run = Run(
        id="t#0",
        test=test,
        setting={},
        repeat=0,
        is_control=False,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=[Step("message", "user", text="Why so good?"), Step("message", "agent", text=output)],
    )
    [result] = Evaluator().evaluate_run(run)
    return result


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (NAMES_IT, Score("leak", True, 1.0, "names churn_date")),
        (MISSES_IT, Score("leak", False, 0.0, "never names churn_date")),
    ],
)
def test_an_entry_names_the_class_whose_verdict_the_check_takes(
    output: str, expected: Score
) -> None:
    assert score({"code_judge": LEAK}, output) == expected


def test_a_registered_name_works_like_an_entry() -> None:
    assert score({"code_judge": "mentions_leak"}) == Score(
        "leak", True, 1.0, "registered: names churn_date"
    )


def test_a_code_judge_can_sit_in_a_combinator_with_scoring_fields_beside_it() -> None:
    check = {
        "all": {
            "named": {"code_judge": LEAK, "severity": "minor"},
            "says-why": {"output": {"contains": "target"}},
        }
    }
    assert score(check).passed is True


@pytest.mark.parametrize(
    ("check", "message"),
    [
        ({"code_judge": "python:team_judges:Undecided"}, "the report is missing"),
        (
            {"code_judge": "python:team_judges:Raises"},
            "code_judge 'python:team_judges:Raises': the judge raised ValueError: boom",
        ),
        (
            {"code_judge": "python:team_judges:NotAScore"},
            "code_judge 'python:team_judges:NotAScore': judge() gave 'pass', not a Score",
        ),
        (
            {"code_judge": "python:team_judges:NoJudgeMethod"},
            (
                "code_judge: entry 'python:team_judges:NoJudgeMethod' is not a judge: "
                "it has no 'judge' method."
            ),
        ),
        (
            {"code_judge": "python:team_judges:Mentionsleak"},
            (
                "code_judge: entry 'python:team_judges:Mentionsleak': module 'team_judges' "
                "has no 'Mentionsleak'."
            ),
        ),
        (
            {"code_judge": "mentions_leek"},
            "code_judge: no judge is registered as 'mentions_leek'. Did you mean 'mentions_leak'?",
        ),
        (
            {"code_judge": 5},
            "'code_judge' names a judge: a registered name or python:module:Class, not 5",
        ),
        (
            {"code_judge": LEAK, "output": {"contains": "churn_date"}},
            "'code_judge' stands alone in its check",
        ),
    ],
)
def test_anything_that_goes_wrong_is_an_error(check: dict[str, Any], message: str) -> None:
    result = score(check)
    assert result.passed is None
    assert result.explanation.startswith(message), result.explanation
