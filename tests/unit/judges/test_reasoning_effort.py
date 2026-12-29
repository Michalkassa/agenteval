"""`reasoning_effort` in the judge settings: sent to the server, and kept with each verdict (6.16).

Whatever stands in for the server or the model is in this file, never the network.
"""

from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from agenteval.judges import client
from agenteval.judges.service import JudgeService
from agenteval.language.schema.project import JudgeSettings

MODEL = "qwen3.5:4b"
REPLY = '{"reason": "It is.", "verdict": "pass"}'


def settings(effort: str | None) -> JudgeSettings:
    given = {} if effort is None else {"reasoning_effort": effort}
    return JudgeSettings.model_validate({"model": MODEL, **given})


def sent(monkeypatch: pytest.MonkeyPatch, effort: str | None) -> dict[str, Any]:
    """The body `client.ask` sends."""
    bodies: list[dict[str, Any]] = []

    def urlopen(request: urllib.request.Request, *args: Any, **kwargs: Any) -> io.BytesIO:
        assert isinstance(request.data, bytes)
        bodies.append(json.loads(request.data))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": REPLY}}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    client.ask("Judge this.", MODEL, settings(effort))
    [body] = bodies
    return body


def judge(effort: str | None, cache: Path | None = None) -> tuple[str, list[str]]:
    """The model the verdict is kept with, and the models asked."""
    asked: list[str] = []

    def ask(prompt: str, model: str, settings: JudgeSettings) -> str:
        asked.append(model)
        return REPLY

    _, [call] = JudgeService(settings(effort), ask=ask, cache=cache).judge("Is polite", "Hi", "Hi")
    return call.model, asked


def test_the_effort_is_sent_beside_the_plain_model_name(monkeypatch: pytest.MonkeyPatch) -> None:
    body = sent(monkeypatch, "none")
    assert (body["model"], body["reasoning_effort"]) == (MODEL, "none")


def test_no_effort_is_sent_unless_it_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "reasoning_effort" not in sent(monkeypatch, None)


def test_a_verdict_is_kept_with_the_effort_and_the_model_asked_by_its_name() -> None:
    assert judge("none") == (f"{MODEL} (reasoning_effort: none)", [MODEL])


def test_a_verdict_without_an_effort_is_kept_with_the_plain_model_name() -> None:
    assert judge(None) == (MODEL, [MODEL])


def test_only_a_different_effort_asks_again(tmp_path: Path) -> None:
    cache = tmp_path / "judge-cache.jsonl"
    asked = [len(judge(effort, cache)[1]) for effort in (None, "none", "low", "none", None)]
    assert asked == [1, 1, 1, 0, 0]
