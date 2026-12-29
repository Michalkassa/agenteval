"""`agenteval run` with an agent that has a `container:` (design 9.6, #144)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app

ADAPTER = """
import subprocess
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

class Adapter(BaseAdapter):
    def connect(self, env, config):
        self.env = env
    def respond(self, message):
        command = COMMAND
        done = subprocess.run(command, cwd=self.env.workdir, capture_output=True, text=True)
        yield Step("message", "agent", text=done.stdout)
    def disconnect(self):
        pass
"""
INSIDE, OUTSIDE = 'self.env.command(["echo", "hello"])', '["echo", "hello"]'
CONTAINER = "container:\n  image: alpine:3\n"
WARNING = "the agent ran outside its container: its adapter never used env.command"


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    yield repo / "eval"
    sys.modules.pop("adapter", None)


def run(eval_folder: Path, command: str, container: str) -> list[str]:
    """The lines `agenteval run` prints for an agent that runs `command`."""
    (eval_folder / "adapter.py").write_text(ADAPTER.replace("COMMAND", command))
    [agent] = (eval_folder / "agents").glob("*.yaml")
    agent.write_text(agent.read_text() + container)
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    assert result.exception is None or isinstance(result.exception, SystemExit), result.output
    return result.output.splitlines()


def test_an_agent_run_outside_its_container_is_warned_about(
    docker: None, eval_folder: Path
) -> None:
    lines = run(eval_folder, OUTSIDE, CONTAINER)
    assert f"warning  smoke/answers#0  {WARNING}" in lines
    assert any(line.startswith("pass   smoke/answers#0") for line in lines)


def test_an_agent_run_in_its_container_is_not_warned_about(docker: None, eval_folder: Path) -> None:
    lines = run(eval_folder, INSIDE, CONTAINER)
    assert any(line.startswith("pass   smoke/answers#0") for line in lines)
    assert [line for line in lines if line.startswith("warning")] == []


@pytest.mark.parametrize("command", [INSIDE, OUTSIDE])
def test_without_a_container_there_is_no_warning(eval_folder: Path, command: str) -> None:
    lines = run(eval_folder, command, "")
    assert any(line.startswith("pass   smoke/answers#0") for line in lines)
    assert [line for line in lines if line.startswith("warning")] == []


def test_an_eval_folder_that_is_the_agents_code_is_an_error_not_a_crash(
    docker: None, eval_folder: Path
) -> None:
    settings = eval_folder / "agenteval.yaml"
    settings.write_text(settings.read_text().replace("agent_root: ..", "agent_root: ."))
    output = "\n".join(run(eval_folder, INSIDE, CONTAINER))
    assert "error  smoke/answers#0" in output and "agent_root" in output
    assert WARNING not in output  # the agent never ran
