"""Connecting an agent by following the files `agenteval init` writes (design 9.6, 19.2)."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from ruamel.yaml import YAML
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.plugins.registry import load_entry
from agenteval.traces.store import ResultsStore

NO_PROBLEMS = (0, "No problems in 5 files.\n")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An agent's repository after `init`, with the agent in agent.py at its root."""
    repo = tmp_path / "my-agent"
    repo.mkdir()
    (repo / "agent.py").write_text("import sys\nprint('agent.py was asked:', sys.argv[-1])\n")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert agenteval("init")[0] == 0
    yield repo
    sys.modules.pop("adapter", None)


def agenteval(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, list(args))
    return result.exit_code, result.output


def uncomment(path: Path, key: str) -> dict:
    """Remove the `# ` before `key:` and the indented lines under it; the file's new content."""
    block = re.compile(rf"^# {key}:.*\n(?:#  .*\n)*", re.MULTILINE)
    text = path.read_text()
    assert block.search(text), f"{path.name} has no commented `{key}:`"
    path.write_text(block.sub(lambda m: re.sub(r"(?m)^# ", "", m.group()), text, count=1))
    return YAML(typ="safe").load(path.read_text())


def answer_of_a_passing_run(repo: Path) -> str:
    code, output = agenteval("run", "workflows/quick.yaml")
    assert code == 0, output
    [results] = [p for p in (repo / "eval" / "results").iterdir() if p.is_dir()]
    [saved] = ResultsStore(results).load_runs()
    return saved.trace[1].text or ""


def test_a_command_with_agent_root_runs_the_agent_in_the_repository(repo: Path) -> None:
    agent = repo / "eval" / "agents" / "my-agent.yaml"
    command = f"config:\n  command:\n    - {sys.executable}\n    - AGENT_ROOT/agent.py\n"
    agent.write_text(agent.read_text() + command)
    assert answer_of_a_passing_run(repo) == "agent.py was asked: Hello, what can you do?"


def test_agent_root_is_replaced_inside_any_word_before_env_command(repo: Path) -> None:
    commands: list[list[str]] = []

    class RecordingEnvironment:
        workdir = repo

        def command(self, args: list[str]) -> list[str]:
            commands.append(args)
            return [sys.executable, "-c", ""]

    agenteval("validate")  # puts eval/ on the Python path
    adapter = load_entry("python:adapter:Adapter", "adapter")()  # type: ignore[operator]
    words = ["env", "PYTHONPATH=AGENT_ROOT", "AGENT_ROOT/a:AGENT_ROOT/b", "-m", "agent_root"]
    adapter.start(RecordingEnvironment(), {"command": words})
    adapter.send("hi")
    adapter.stop()
    replaced = ["env", f"PYTHONPATH={repo}", f"{repo}/a:{repo}/b", "-m", "agent_root", "hi"]
    assert commands == [replaced]


def test_the_commented_config_runs_agent_py_once_uncommented(repo: Path) -> None:
    agent = repo / "eval" / "agents" / "my-agent.yaml"
    command = uncomment(agent, "config")["config"]["command"]
    assert agenteval("validate") == NO_PROBLEMS
    assert "AGENT_ROOT/agent.py" in command
    # `python` may not exist on this machine
    agent.write_text(re.sub(r"- python3?(?=\s)", f"- {sys.executable}", agent.read_text()))
    assert answer_of_a_passing_run(repo) == "agent.py was asked: Hello, what can you do?"


def test_the_commented_container_validates_once_uncommented(repo: Path) -> None:
    container = uncomment(repo / "eval" / "agents" / "my-agent.yaml", "container")["container"]
    assert container["image"] and isinstance(container["show"], list) and container["show"]
    assert agenteval("validate") == NO_PROBLEMS


def test_the_commented_require_container_validates_once_uncommented(repo: Path) -> None:
    project = uncomment(repo / "eval" / "agenteval.yaml", "require_container")
    assert project["require_container"] is True
    assert agenteval("validate") == NO_PROBLEMS
