"""validate refuses a judge model that is the agent's own: it would mark its own work (#165)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agenteval.language.validate import validate

AGENT_MODEL = "qwen3.5:9b"
HINT = "Use a different model under judge → model in agenteval.yaml, or on the check."


def project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    judge_model: str,
    check: str = "judge: Explains the leak",
    vary: str = "",
) -> None:
    files = {
        "agenteval.yaml": f"project: p\njudge:\n  model: {judge_model}\n",
        "agents/agent.yaml": (
            f"agent: a\nentry: python:adapter:Adapter\nconfig:\n  model: {AGENT_MODEL}\n"
        ),
        "suites/basic.yaml": (
            "group: basic\ntests:\n  t:\n    input:\n      message: hi\n    expect:\n"
            f"      explains:\n        output:\n          {check}\n"
        ),
        "workflows/quick.yaml": f"workflow: quick\nagent: agents/agent\nrun: suites/basic\n{vary}",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    monkeypatch.chdir(tmp_path)


def found() -> list[tuple[str, str, str | None]]:
    problems, _ = validate()
    return [(p.location.field, p.message, p.hint) for p in problems]


def test_a_judge_model_that_is_the_agent_s_own_is_a_problem_at_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, judge_model=AGENT_MODEL)
    assert found() == [
        (
            "tests.t.expect.explains",
            (
                "the judge model 'qwen3.5:9b' is the agent's own "
                "(agents/agent.yaml config → model), so the agent would mark its own work."
            ),
            HINT,
        )
    ]


def test_a_different_judge_model_is_fine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project(tmp_path, monkeypatch, judge_model="llama3.1:8b")
    assert found() == []


def test_a_model_a_workflow_varies_the_agent_to_counts_as_the_agent_s_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    vary = (
        "vary:\n  agent:\n    config:\n      model:\n        - qwen3.5:9b\n        - llama3.1:8b\n"
    )
    project(tmp_path, monkeypatch, judge_model="llama3.1:8b", vary=vary)
    assert [message for _, message, _ in found()] == [
        (
            "the judge model 'llama3.1:8b' is the agent's own "
            "(workflows/quick.yaml vary → agent → config → model), "
            "so the agent would mark its own work."
        )
    ]


def test_a_check_s_own_judge_model_is_checked_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    check = f"judge:\n            criteria: Explains the leak\n            model: {AGENT_MODEL}"
    project(tmp_path, monkeypatch, judge_model="llama3.1:8b", check=check)
    assert [field for field, _, _ in found()] == ["tests.t.expect.explains"]


def test_a_check_s_own_model_replaces_the_project_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    check = "judge:\n            criteria: Explains the leak\n            model: llama3.1:8b"
    project(tmp_path, monkeypatch, judge_model=AGENT_MODEL, check=check)
    assert found() == []


def test_checks_without_a_judge_are_not_affected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, judge_model=AGENT_MODEL, check="contains: leak")
    assert found() == []
