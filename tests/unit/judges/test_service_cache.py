"""Judge verdicts are cached by the prompt and the model (design 6.16, 14, #54).

Judging the same answer again asks nothing and gives the same verdict, even after a
restart; any change to a word of the prompt or to the model asks again. A fake model
counts its calls, so no test reaches the network.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Judged
from agenteval.judges.client import JudgeError
from agenteval.judges.service import JudgeService
from agenteval.language.schema.project import JudgeSettings

MESSAGE = "Train a churn model and explain any leak."
OUTPUT = "churn_date leaks the target, so I dropped it."
SETTINGS = JudgeSettings(model="llama3.1:8b")
PASS = json.dumps({"reason": "It names the leak.", "verdict": "pass"})
LONG_FORM = {
    "criteria": "Names the leaking column",
    "examples": {"named": {"answer": "churn_date leaks.", "verdict": "pass"}},
}


def compare_reply(verdict: str) -> str:
    return json.dumps({"reason": "It says when churn_date is filled in.", "verdict": verdict})


@dataclass
class FakeModel:
    """Answers in turn with `replies` (the last one again when they run out); a reply
    that is an exception is raised. Keeps each (prompt, model) it was asked."""

    replies: list[str | Exception] = field(default_factory=lambda: [PASS])
    asked: list[tuple[str, str]] = field(default_factory=list)

    def __call__(self, prompt: str, model: str, settings: JudgeSettings) -> str:
        self.asked.append((prompt, model))
        reply = self.replies[min(len(self.asked), len(self.replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply


Verdict = tuple[tuple[bool | None, float, str], tuple[Judged, ...]]


def judge(
    cache: Path | None,
    model: FakeModel,
    value: Any = "Names the leaking column",
    subject: str = OUTPUT,
    message: str = MESSAGE,
    settings: JudgeSettings = SETTINGS,
) -> Verdict:
    service = JudgeService(settings, ask=model, cache=cache)
    result, calls = service.judge(value, subject, message)
    return (result.passed, result.value, result.explanation), calls


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    return tmp_path / "results" / "judge-cache.jsonl"


def test_judging_again_asks_nothing_and_gives_the_same_verdict(cache: Path) -> None:
    model = FakeModel()
    service = JudgeService(SETTINGS, ask=model, cache=cache)
    first = service.judge("Names the leaking column", OUTPUT, MESSAGE)
    again = service.judge("Names the leaking column", OUTPUT, MESSAGE)
    assert len(model.asked) == 1
    assert again == first
    assert first[0].passed is True


def test_the_cache_is_read_back_from_disk_after_a_restart(cache: Path) -> None:
    model = FakeModel()
    first = judge(cache, model)
    again = judge(cache, model)  # a new service: nothing kept in memory
    assert len(model.asked) == 1
    assert again == first


@pytest.mark.parametrize(
    "separator", ["\u2028", "\u2029", "\u0085"], ids=["U+2028", "U+2029", "U+0085"]
)
def test_a_reply_with_a_line_separator_is_found_after_a_restart(
    cache: Path, separator: str
) -> None:
    reason = f"It names the leak.{separator}It explains it."
    model = FakeModel([json.dumps({"reason": reason, "verdict": "pass"}, ensure_ascii=False)])
    first = judge(cache, model)
    again = judge(cache, model)
    assert first[0][0] is True
    assert len(model.asked) == 1
    assert again == first


CHANGED_EXAMPLE = LONG_FORM | {
    "examples": {"named": {"answer": "churn_date leaks!", "verdict": "pass"}}
}


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ({}, {"value": "Names the leaking column and why"}),  # the criteria
        ({"value": LONG_FORM}, {"value": CHANGED_EXAMPLE}),  # an example
        ({}, {"subject": "churn_date leaks the target, so I removed it."}),  # the answer
        ({}, {"message": "Train a churn model."}),  # the run's input message
    ],
    ids=["criteria", "example", "answer", "input"],
)
def test_changing_any_word_of_the_prompt_asks_again(
    cache: Path, before: dict[str, Any], after: dict[str, Any]
) -> None:
    model = FakeModel()
    judge(cache, model, **before)
    judge(cache, model, **after)
    assert len(model.asked) == 2


def test_changing_the_model_asks_again(cache: Path) -> None:
    model = FakeModel()
    judge(cache, model)
    _, calls = judge(cache, model, settings=JudgeSettings(model="qwen2.5:7b"))
    assert [asked_model for _, asked_model in model.asked] == ["llama3.1:8b", "qwen2.5:7b"]
    assert [call.model for call in calls] == ["qwen2.5:7b"]


def test_a_compare_judges_two_orders_are_cached_apart(cache: Path) -> None:
    # The run's answer is A in the first order and B in the second: better both ways.
    model = FakeModel([compare_reply("A"), compare_reply("B")])
    value = {"criteria": "Explains the leak more clearly", "compare": "churn_date looks odd."}
    first = judge(cache, model, value)
    again = judge(cache, model, value)
    assert len(model.asked) == 2
    assert again == first
    assert first[0][0] is True
    assert len(first[1]) == 2


def test_a_failed_model_call_is_not_cached(cache: Path) -> None:
    model = FakeModel([JudgeError("could not reach the judge server"), PASS])
    failed, _ = judge(cache, model)
    passed, _ = judge(cache, model)
    assert failed[0] is None
    assert passed[0] is True
    assert len(model.asked) == 2


def test_the_api_key_is_neither_part_of_the_key_nor_stored(
    cache: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = JudgeSettings(model="llama3.1:8b", api_key_env="JUDGE_API_KEY")
    model = FakeModel()
    monkeypatch.setenv("JUDGE_API_KEY", "sk-first-secret")
    judge(cache, model, settings=settings)
    monkeypatch.setenv("JUDGE_API_KEY", "sk-second-secret")
    judge(cache, model, settings=settings)
    assert len(model.asked) == 1
    assert "sk-first-secret" not in cache.read_text()


def test_an_unreadable_cache_line_is_asked_again_then_cached(cache: Path) -> None:
    cache.parent.mkdir(parents=True)
    cache.write_text('{"half a line\n')
    model = FakeModel()
    first = judge(cache, model)
    again = judge(cache, model)
    assert len(model.asked) == 1
    assert again == first
    assert first[0][0] is True


def test_without_a_cache_every_judging_asks(cache: Path) -> None:
    model = FakeModel()
    judge(None, model)
    judge(None, model)
    assert len(model.asked) == 2
    assert not cache.exists()
