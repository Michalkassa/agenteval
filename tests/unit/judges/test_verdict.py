"""Reading a judge's reply: a level of its scale, or an error (design 6.16, #164)."""

from __future__ import annotations

import importlib
import json
from typing import Any

import pytest

from agenteval.evaluation.matchers import MatchResult
from agenteval.judges.spec import read_judge


def read_verdict(judge: Any, reply: str) -> MatchResult:
    """`agenteval.judges.verdict.read_verdict`, imported per test so each test fails on its own."""
    module = importlib.import_module("agenteval.judges.verdict")
    result = module.read_verdict(judge, reply)
    assert isinstance(result, MatchResult)
    return result


def judge_on(scale: list[Any], pass_level: Any = None) -> Any:
    value: dict[str, Any] = {"criteria": "Explains the leak", "scale": scale}
    if pass_level is not None:
        value["pass"] = pass_level
    judge, problems = read_judge(value)
    assert problems == [] and judge is not None
    return judge


LEAK = ["wrong", "vague", "clear"]


def reply(verdict: Any, reason: str = "Names the column and why.") -> str:
    return json.dumps({"reason": reason, "verdict": verdict})


def test_the_best_level_passes_with_value_1_and_the_reason_as_explanation() -> None:
    assert read_verdict(judge_on(LEAK, "clear"), reply("clear")) == MatchResult(
        True, 1.0, "clear (3 of 3): Names the column and why."
    )


@pytest.mark.parametrize(("verdict", "value"), [("vague", 0.5), ("wrong", 0.0)])
def test_a_level_below_pass_fails_with_its_place_on_the_scale(verdict: str, value: float) -> None:
    result = read_verdict(judge_on(LEAK, "clear"), reply(verdict, "Misses why."))
    position = LEAK.index(verdict) + 1
    assert result == MatchResult(False, value, f"{verdict} ({position} of 3): Misses why.")


@pytest.mark.parametrize(
    ("verdict", "passed"), [("wrong", False), ("vague", True), ("clear", True)]
)
def test_every_level_at_or_above_pass_passes(verdict: str, passed: bool) -> None:
    assert read_verdict(judge_on(LEAK, "vague"), reply(verdict)).passed is passed


def test_a_reply_in_a_json_fence_is_read_from_inside_it() -> None:
    fenced = "```json\n" + reply("clear") + "\n```"
    assert read_verdict(judge_on(LEAK), fenced).passed is True


@pytest.mark.parametrize("verdict", ["CLEAR", "  clear  ", "Clear"])
def test_labels_match_ignoring_case_and_surrounding_spaces(verdict: str) -> None:
    result = read_verdict(judge_on(LEAK), reply(verdict))
    assert (result.passed, result.explanation) == (
        True,
        "clear (3 of 3): Names the column and why.",
    )


@pytest.mark.parametrize("verdict", [4, "4", " 4 "])
def test_a_number_matches_the_level_written_as_that_number(verdict: Any) -> None:
    result = read_verdict(judge_on([1, 2, 3, 4, 5], 4), reply(verdict))
    assert result == MatchResult(True, 0.75, "4 (4 of 5): Names the column and why.")


def test_a_verdict_not_on_the_scale_is_an_error_naming_it_and_the_scale() -> None:
    result = read_verdict(judge_on(LEAK), reply("great"))
    assert result == MatchResult(
        None, 0.0, "the judge's verdict 'great' is not on the scale (wrong, vague, clear)."
    )


@pytest.mark.parametrize(
    "text",
    [
        "Sure! The answer is clear.",
        json.dumps({"reason": "Names it.", "score": "clear"}),
        json.dumps(["clear"]),
    ],
)
def test_a_reply_that_is_not_json_with_a_verdict_is_an_error_quoting_it(text: str) -> None:
    result = read_verdict(judge_on(LEAK), text)
    assert result == MatchResult(
        None, 0.0, f"the judge's reply is not JSON with a verdict: {text!r}"
    )


def test_only_the_first_200_characters_of_a_long_reply_are_quoted() -> None:
    result = read_verdict(judge_on(LEAK), "x" * 500)
    assert result.passed is None
    assert "x" * 200 in result.explanation and "x" * 201 not in result.explanation


@pytest.mark.parametrize("text", ["", "   \n"])
def test_an_empty_reply_is_an_error(text: str) -> None:
    assert read_verdict(judge_on(LEAK), text) == MatchResult(None, 0.0, "the judge gave no reply.")
