"""validate refuses an llm user whose model is the agent's own: it would talk to itself (#51)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agenteval.language.validate import validate

AGENT_MODEL = "qwen3.5:9b"
OTHER = "llama3.1:8b"


@pytest.fixture(autouse=True)
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A valid project: an agent with a model, an llm user and a scripted one, no workflow."""
    files = {
        "agenteval.yaml": f"project: p\njudge:\n  model: {OTHER}\n",
        "agents/agent.yaml": agent(AGENT_MODEL),
        "agents/other.yaml": agent("mistral"),
        "users/analyst.yaml": analyst(f"model: {AGENT_MODEL}\n"),
        "users/scripted.yaml": (
            "user: scripted\nreplies:\n  r:\n    when:\n      actor: agent\n    reply: ok\n"
        ),
        "suites/basic.yaml": (
            "group: basic\ntests:\n  t:\n    input:\n      message: hi\n    expect:\n"
            "      answers:\n        output:\n          empty: false\n"
        ),
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    (tmp_path / "workflows").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path


def agent(model: str) -> str:
    return f"agent: a\nentry: python:adapter:Adapter\nconfig:\n  model: {model}\n"


def analyst(model: str = "") -> str:
    return f"user: analyst\ntype: llm\npersona: A busy analyst\n{model}"


def workflow(
    project: Path, name: str, agent: str = "agent", user: str = "analyst", more: str = ""
) -> None:
    (project / "workflows" / f"{name}.yaml").write_text(
        f"workflow: {name}\nagent: agents/{agent}\nuser: users/{user}\nrun: suites/basic\n{more}"
    )


def messages() -> list[str]:
    return [problem.message for problem in validate()[0]]


def test_a_user_model_that_is_the_agent_s_own_is_a_problem(project: Path) -> None:
    workflow(project, "quick")
    [message] = messages()
    assert "the user model 'qwen3.5:9b' is the agent's own" in message


def test_the_judge_model_a_user_falls_back_to_is_checked(project: Path) -> None:
    (project / "users" / "analyst.yaml").write_text(analyst())
    (project / "agenteval.yaml").write_text(f"project: p\njudge:\n  model: {AGENT_MODEL}\n")
    workflow(project, "quick")
    [message] = messages()
    assert "the user model 'qwen3.5:9b' is the agent's own" in message


def test_a_model_the_workflow_varies_the_agent_to_counts_as_the_agent_s_own(project: Path) -> None:
    vary = (
        f"vary:\n  agent:\n    config:\n      model:\n        - mistral\n        - {AGENT_MODEL}\n"
    )
    workflow(project, "quick", agent="other", more=vary)
    [message] = messages()
    assert "the user model 'qwen3.5:9b' is the agent's own" in message


def test_each_workflow_that_pairs_them_has_its_own_problem(project: Path) -> None:
    workflow(project, "quick")
    workflow(project, "nightly")
    workflow(project, "fine", agent="other")
    found = messages()
    assert len(found) == 2
    assert all("the user model 'qwen3.5:9b' is the agent's own" in m for m in found)


def test_a_different_user_model_is_fine(project: Path) -> None:
    # The user's own model replaces the judge's, which here is the agent's.
    (project / "users" / "analyst.yaml").write_text(analyst(f"model: {OTHER}\n"))
    (project / "agenteval.yaml").write_text(f"project: p\njudge:\n  model: {AGENT_MODEL}\n")
    workflow(project, "quick")
    assert messages() == []


def test_a_scripted_user_has_no_model_to_check(project: Path) -> None:
    (project / "agenteval.yaml").write_text(f"project: p\njudge:\n  model: {AGENT_MODEL}\n")
    workflow(project, "quick", user="scripted")
    assert messages() == []
