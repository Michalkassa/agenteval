"""An agent file's `container:` settings (design 6.13, 9.6, #144)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agenteval.errors import Problem, format_problems
from agenteval.language.loader import load_file
from agenteval.language.schema.agent import AgentFile
from agenteval.language.validate import validate

AGENT = "agent: a\nentry: python:adapter:Adapter\n"


def problems(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, container: str) -> list[Problem]:
    (tmp_path / "agenteval.yaml").write_text("project: p\n")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "a.yaml").write_text(AGENT + container)
    monkeypatch.chdir(tmp_path)
    return validate()[0]


def test_an_image_alone_means_no_network_and_no_variables(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text(AGENT + "container:\n  image: python:3.13-slim\n")
    agent = load_file(tmp_path / "a.yaml").model
    assert isinstance(agent, AgentFile) and agent.container is not None
    container = agent.container
    assert (container.image, container.network, container.env) == ("python:3.13-slim", False, [])


def test_every_container_setting_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = "container:\n  image: x\n  network: true\n  env:\n    - OPENAI_API_KEY\n    - _k2\n"
    assert problems(tmp_path, monkeypatch, text) == []


def test_a_container_needs_an_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    [problem] = problems(tmp_path, monkeypatch, "container:\n  network: true\n")
    assert (problem.location.field, problem.message) == ("container.image", "'image' is missing.")


@pytest.mark.parametrize("entry", ["sk-abc.123", "1sk", "KEY=sk-abc.123", "KEY: sk-abc.123"])
def test_a_value_pasted_into_env_is_a_problem_that_does_not_repeat_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str
) -> None:
    text = f"container:\n  image: x\n  env:\n    - {entry}\n"
    [problem] = problems(tmp_path, monkeypatch, text)
    assert str(problem.location.field).startswith("container.env")
    shown = format_problems([problem])
    assert entry not in shown and "sk-abc.123" not in shown
