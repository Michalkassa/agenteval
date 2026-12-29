"""Whether each run was isolated from its tests, and `require_container:` (design 9.6)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run
from agenteval.traces.store import ResultsStore

# Notes each start in a file outside the agent's repository.
ADAPTER = """
import subprocess
from pathlib import Path
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

class Adapter(BaseAdapter):
    def connect(self, env, config):
        with (Path(__file__).parents[2] / "started.txt").open("a") as log:
            log.write(config["name"] + "\\n")
        self.env, self.inside = env, config["inside"]
    def respond(self, message):
        command = ["echo", "hello"]
        if self.inside:
            command = self.env.command(command)
        done = subprocess.run(command, capture_output=True, text=True)
        yield Step("message", "agent", text=done.stdout)
    def disconnect(self):
        pass
"""
SUITE = """
group: smoke
tests:
  answers:
    input:
      message: Hi
    expect:
      greets:
        output:
          contains: hello
"""
FAILING_CHECK = "      says-bye:\n        output:\n          contains: bye\n"
# Answers as docker does, but runs the command of `docker exec` on this machine.
FAKE_DOCKER = """#!/bin/sh
case "$1" in
  exec) shift 5; exec "$@" ;;
  run) echo fake-container ;;
esac
"""
NOTE = "not isolated: without a container, the agent could have read its tests"


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo, programs = tmp_path / "my-agent", tmp_path / "bin"
    repo.mkdir()
    programs.mkdir()
    (programs / "docker").write_text(FAKE_DOCKER)
    (programs / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", str(programs), prepend=":")
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    folder = repo / "eval"
    (folder / "adapter.py").write_text(ADAPTER)
    (folder / "suites" / "smoke.yaml").write_text(SUITE)
    yield folder
    sys.modules.pop("adapter", None)


def write_agent(folder: Path, name: str, container: bool, inside: bool = True) -> None:
    """An agent whose adapter uses `env.command` when `inside`."""
    (folder / "agents" / f"{name}.yaml").write_text(
        f"agent: {name}\nentry: python:adapter:Adapter\n"
        f"config:\n  name: {name}\n  inside: {str(inside).lower()}\n"
        + ("container:\n  image: alpine:3\n" if container else "")
    )


def add(path: Path, text: str) -> None:
    with path.open("a") as file:
        file.write(text)


def run(folder: Path) -> tuple[int, list[str], list[Run]]:
    """The exit code, the output's lines and the saved runs."""
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    if result.exception and not isinstance(result.exception, SystemExit):
        raise result.exception
    [results] = [p for p in (folder / "results").iterdir() if p.is_dir()]
    return result.exit_code, result.output.splitlines(), ResultsStore(results).load_runs()


def notes(lines: list[str]) -> list[str]:
    """The notes printed before the totals."""
    [totals] = [n for n, line in enumerate(lines) if " passed, " in line]
    return [line for line in lines[:totals] if line.startswith("note")]


@pytest.mark.parametrize(
    ("container", "inside", "isolated"),
    [(True, True, True), (True, False, False), (False, True, False)],
)
def test_a_saved_run_says_whether_it_was_isolated(
    eval_folder: Path, container: bool, inside: bool, isolated: bool
) -> None:
    write_agent(eval_folder, "my-agent", container, inside)
    _, lines, [saved] = run(eval_folder)
    assert saved.record.isolated is isolated
    assert notes(lines) == ([] if isolated else [f"note  1 of 1 run was {NOTE}"])


@pytest.mark.parametrize(
    ("agent_isolated", "counted"), [(True, "1 of 3 runs was"), (False, "2 of 3 runs were")]
)
def test_the_note_counts_smoke_and_control_runs(
    eval_folder: Path, agent_isolated: bool, counted: str
) -> None:
    write_agent(eval_folder, "my-agent", container=agent_isolated)
    write_agent(eval_folder, "other", container=not agent_isolated)
    workflow = eval_folder / "workflows" / "quick.yaml"
    add(workflow, "smoke:\n  tests:\n    - answers\ncontrols:\n  - agents/other\n")
    _, lines, _ = run(eval_folder)
    assert notes(lines) == [f"note  {counted} {NOTE}"]


def test_the_note_leaves_out_a_run_that_could_not_be_set_up(eval_folder: Path) -> None:
    write_agent(eval_folder, "my-agent", container=False)
    write_agent(eval_folder, "gone", container=False)
    gone = eval_folder / "agents" / "gone.yaml"
    gone.write_text(gone.read_text().replace(":Adapter", ":NoSuchAdapter"))
    add(eval_folder / "workflows" / "quick.yaml", "controls:\n  - agents/gone\n")
    _, lines, _ = run(eval_folder)
    assert notes(lines) == [f"note  1 of 1 run was {NOTE}"]


@pytest.mark.parametrize("control", [False, True])
def test_require_container_does_not_start_an_agent_without_one(
    eval_folder: Path, tmp_path: Path, control: bool
) -> None:
    add(eval_folder / "agenteval.yaml", "\nrequire_container: true\n")
    write_agent(eval_folder, "my-agent", container=control)
    name, agent, started = "smoke/answers#0", "my-agent", []
    if control:
        write_agent(eval_folder, "loose", container=False)
        add(eval_folder / "workflows" / "quick.yaml", "controls:\n  - agents/loose\n")
        name, agent, started = f"{name}@control:agents/loose", "loose", ["my-agent"]
    code, lines, saved = run(eval_folder)
    [error] = [line for line in lines if line.startswith("error")]
    assert error.startswith(f"error  {name}  ")
    assert error.endswith(
        f"{agent} has no container, and agenteval.yaml has require_container: true"
    )
    log = tmp_path / "started.txt"
    assert (log.read_text().split() if log.exists() else []) == started
    assert len(saved) == len(started)
    assert code == 1


def test_require_container_makes_every_score_of_a_bypassed_container_an_error(
    eval_folder: Path,
) -> None:
    add(eval_folder / "agenteval.yaml", "\nrequire_container: true\n")
    add(eval_folder / "suites" / "smoke.yaml", FAILING_CHECK)
    write_agent(eval_folder, "my-agent", container=True, inside=False)
    code, lines, [saved] = run(eval_folder)
    assert [(s.check, s.passed) for s in saved.scores] == [("greets", None), ("says-bye", None)]
    assert all("not isolated" in s.explanation for s in saved.scores)
    assert "1 run: 0 passed, 0 failed, 1 errors." in lines
    assert code == 1


@pytest.mark.parametrize(("required", "container"), [("true", True), ("false", False)])
def test_a_run_that_require_container_allows_passes(
    eval_folder: Path, required: str, container: bool
) -> None:
    add(eval_folder / "agenteval.yaml", f"\nrequire_container: {required}\n")
    write_agent(eval_folder, "my-agent", container)
    code, lines, _ = run(eval_folder)
    assert "1 run: 1 passed, 0 failed, 0 errors." in lines
    assert code == 0
