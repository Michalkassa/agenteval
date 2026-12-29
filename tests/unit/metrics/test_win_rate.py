"""Which of two result sets has the answers a compare judge prefers (design 6.16, 10, #171)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Step, Test
from agenteval.judges.client import JudgeError
from agenteval.judges.service import JudgeService
from agenteval.language.schema.project import JudgeSettings
from agenteval.metrics.stats import StatsError, wilson_interval
from agenteval.metrics.win_rate import Tally, WinRate, win_rate

JUDGE = {"criteria": "Names the leak", "compare": "$other"}
ANSWERS = re.compile(r"Answer [AB]:\n<<<\n(.*?)\n>>>", re.DOTALL)


@dataclass
class FakeModel:
    """Gives `choose`'s verdict on answers A and B, and keeps the prompts and the answers."""

    choose: Callable[[str, str], str]
    prompts: list[str] = field(default_factory=list)
    asked: list[tuple[str, str]] = field(default_factory=list)

    def __call__(self, prompt: str, model: str, settings: JudgeSettings) -> str:
        first, second = ANSWERS.findall(prompt)
        self.prompts.append(prompt)
        self.asked.append((first, second))
        return json.dumps({"reason": "r", "verdict": self.choose(first, second)})


def clearer(first: str, second: str) -> str:
    """Prefers the answer that says `clear`, in either place."""
    if ("clear" in first) == ("clear" in second):
        return "tie"
    return "A" if "clear" in first else "B"


def make_run(
    answer: str | None,
    repeat: int = 0,
    *,
    test_id: str = "basic/leak",
    setting: dict[str, Any] | None = None,
    prefix: str = "",
    control: str | None = None,
) -> Run:
    """A run whose agent gave `answer`; None for a run that ended without one."""
    trace = [Step("message", "user", text="Is there a leak?")]
    if answer is not None:
        trace += [Step("message", "agent", text=text) for text in ("Let me look.", answer)]
    return Run(
        id=f"{prefix}{test_id}#{repeat}",
        test=Test(test_id, "Is there a leak?", [], {}, {}),
        setting=setting or {},
        repeat=repeat,
        is_control=control is not None,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=trace,
        control=control,
    )


def judged(a: list[Run], b: list[Run], model: FakeModel, **judge: Any) -> WinRate:
    service = JudgeService(JudgeSettings(model="llama3.1:8b"), ask=model)
    return win_rate(a, b, {**JUDGE, **judge}, service)


def counts(tally: Tally) -> tuple[str, int, int, int, int]:
    return tally.name, tally.wins, tally.ties, tally.losses, tally.errors


def test_a_judge_that_always_prefers_the_first_set_gives_a_win_rate_of_1() -> None:
    a, b = [make_run("clear", n) for n in range(3)], [make_run("vague", n) for n in range(3)]
    result = judged(a, b, FakeModel(clearer))
    assert counts(result.overall) == ("every test", 3, 0, 0, 0)
    assert result.overall.rate == 1.0
    assert result.overall.interval == pytest.approx(wilson_interval(3, 3))


def test_a_judge_that_prefers_the_answer_shown_first_gives_only_ties() -> None:
    a, b = [make_run("clear", n) for n in range(2)], [make_run("vague", n) for n in range(2)]
    result = judged(a, b, FakeModel(lambda first, second: "A"))
    assert counts(result.overall) == ("every test", 0, 2, 0, 0)
    assert result.overall.rate == 0.5


@pytest.mark.parametrize("passes", ["worse", "tie", "better"])
def test_wins_ties_and_losses_are_counted_per_test_and_overall(passes: str) -> None:
    def runs(leak: list[str], polite: str) -> list[Run]:
        answers = [make_run(answer, n) for n, answer in enumerate(leak)]
        return [make_run(polite, test_id="basic/polite"), *answers]

    a, b = runs(["clear", "vague"], "vague"), runs(["vague", "vague"], "clear")
    result = judged(a, b[::-1], FakeModel(clearer), **{"pass": passes})  # the level changes nothing
    assert [counts(tally) for tally in (result.overall, *result.tests)] == [
        ("every test", 1, 1, 1, 0),
        ("basic/polite", 0, 0, 1, 0),
        ("basic/leak", 1, 1, 0, 0),
    ]
    assert [tally.rate for tally in (result.overall, *result.tests)] == [0.5, 0.0, 0.75]


@pytest.mark.parametrize("compare", ["$other", "a fixed answer", {"file": "answers/gone.md"}])
def test_the_final_answers_of_the_pair_are_judged_whatever_the_judge_compares_with(
    compare: Any,
) -> None:
    model = FakeModel(clearer)
    judged([make_run("clear")], [make_run("vague")], model, compare=compare)
    assert model.asked == [("clear", "vague"), ("vague", "clear")]
    for prompt in model.prompts:
        assert "Criteria: Names the leak" in prompt
        assert "Input:\n<<<\nIs there a leak?\n>>>" in prompt


def test_runs_are_paired_by_test_and_repeat_and_the_rest_are_counted_not_judged() -> None:
    a = [make_run("clear 0", 0), make_run("clear 1", 1), make_run("clear 2", 2)]
    b = [make_run("vague 3", 3), make_run("vague 1", 1), make_run("x", 0, test_id="basic/other")]
    model = FakeModel(clearer)
    result = judged(a, b, model)
    assert (result.only_a, result.only_b) == (2, 2)
    assert [counts(tally) for tally in result.tests] == [("basic/leak", 1, 0, 0, 0)]
    assert model.asked == [("clear 1", "vague 1"), ("vague 1", "clear 1")]


def test_the_setting_pairs_runs_only_when_a_side_has_several() -> None:
    q8, q4 = {"model": "q8"}, {"model": "q4"}
    one = judged(
        [make_run("clear", setting=q8)], [make_run("vague", setting=q4)], FakeModel(clearer)
    )
    assert (one.overall.wins, one.only_a, one.only_b) == (1, 0, 0)
    a = [make_run("clear", setting=q8), make_run("vague", setting=q4)]
    several = judged(a, [make_run("clear", setting=q4)], FakeModel(clearer))
    assert (several.overall.wins, several.overall.losses, several.only_a) == (0, 1, 1)


def test_control_and_smoke_runs_are_left_out() -> None:
    left_out = [make_run("vague", 1, control="agents/broken"), make_run("vague", prefix="smoke/")]
    result = judged(
        [make_run("clear"), *left_out], [make_run("vague"), *left_out], FakeModel(clearer)
    )
    assert counts(result.overall) == ("every test", 1, 0, 0, 0)
    assert (result.only_a, result.only_b) == (0, 0)


def test_without_pairs_it_says_so_and_asks_nothing() -> None:
    model = FakeModel(clearer)
    with pytest.raises(StatsError, match="no test and repeat in both"):
        judged([make_run("clear", 0)], [make_run("vague", 1)], model)
    assert model.asked == []


@pytest.mark.parametrize(("a", "b"), [(None, "clear"), ("clear", None), (None, None)])
def test_a_pair_without_both_answers_is_an_error_and_is_not_asked(
    a: str | None, b: str | None
) -> None:
    model = FakeModel(clearer)
    result = judged([make_run(a)], [make_run(b)], model)
    assert model.asked == []
    for tally in (result.overall, *result.tests):
        assert (tally.wins, tally.ties, tally.losses, tally.errors) == (0, 0, 0, 1)
        assert (tally.rate, tally.interval) == (None, None)


def test_a_failed_judge_call_is_an_error_left_out_of_the_rate() -> None:
    def unreachable_once(first: str, second: str) -> str:
        if "fails" in first + second:
            raise JudgeError("could not reach the judge server")
        return clearer(first, second)

    a, b = (
        [make_run("clear", 0), make_run("clear fails", 1)],
        [make_run("vague", n) for n in (0, 1)],
    )
    overall = judged(a, b, FakeModel(unreachable_once)).overall
    assert counts(overall) == ("every test", 1, 0, 0, 1)
    assert overall.rate == 1.0
    assert overall.interval == pytest.approx(wilson_interval(1, 1))
