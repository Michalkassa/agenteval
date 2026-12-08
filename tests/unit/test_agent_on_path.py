"""The agent's code on the Python path, and results in the project (design 4.3)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.language.project import add_to_python_path, results_folder
from agenteval.plugins.registry import load_entry

ADAPTER = """\
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

import my_runner  # from the agent's root, not packaged


class MyAdapter(BaseAdapter):
    def connect(self, env, config):
        pass

    def respond(self, message):
        yield Step("message", "agent", text=my_runner.run(message))

    def disconnect(self):
        pass
"""


@pytest.fixture
def agent_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An agent with `my_runner.py` at its root and an adapter in `eval/` importing it."""
    repo = tmp_path / "my-agent"
    (repo / "eval").mkdir(parents=True)
    (repo / "my_runner.py").write_text("def run(message):\n    return 'echo: ' + message\n")
    (repo / "eval" / "adapter.py").write_text(ADAPTER)
    (repo / "eval" / "agenteval.yaml").write_text("project: my-agent\nresults: out/results\n")
    monkeypatch.setattr(sys, "path", list(sys.path))
    yield repo
    for name in ("adapter", "my_runner"):
        sys.modules.pop(name, None)


def test_the_adapter_in_eval_loads_and_imports_the_agents_code(agent_repo: Path) -> None:
    folders = add_to_python_path(agent_repo / "eval")
    assert folders == [(agent_repo / "eval").resolve(), agent_repo.resolve()]
    adapter = load_entry("python:adapter:MyAdapter", "adapter")()  # type: ignore[operator]
    adapter.start(None, {})
    [step] = adapter.send("hello")
    assert step.text == "echo: hello"


def test_adding_twice_keeps_one_copy_first_on_the_path(agent_repo: Path) -> None:
    add_to_python_path(agent_repo / "eval")
    add_to_python_path(agent_repo / "eval")
    assert sys.path[:2] == [str((agent_repo / "eval").resolve()), str(agent_repo.resolve())]
    assert sys.path.count(str(agent_repo.resolve())) == 1


def test_every_command_puts_the_agent_on_the_path(
    agent_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(agent_repo)
    CliRunner().invoke(app, ["validate"])
    assert str(agent_repo.resolve()) in sys.path


def test_results_go_to_the_projects_results_folder(agent_repo: Path, tmp_path: Path) -> None:
    assert (
        results_folder(agent_repo / "eval") == (agent_repo / "eval" / "out" / "results").resolve()
    )
    assert results_folder(tmp_path) == (tmp_path / "results").resolve()  # no agenteval.yaml


def test_a_results_store_defaults_to_the_projects_results_folder(
    agent_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agenteval.traces.store import ResultsStore

    monkeypatch.chdir(agent_repo / "eval")
    store = ResultsStore.create(None, "quick")
    assert store.root.parent == (agent_repo / "eval" / "out" / "results").resolve()
