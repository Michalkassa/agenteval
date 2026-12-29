"""`agenteval run` end to end, on the folder `agenteval init` writes (design 4.2)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.traces.store import ResultsStore


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    yield repo / "eval"
    sys.modules.pop("adapter", None)


def run(*args: str) -> tuple[int, list[str]]:
    result = CliRunner().invoke(app, ["run", *args])
    return result.exit_code, result.output.splitlines()


def test_a_fresh_eval_folder_runs_end_to_end(eval_folder: Path) -> None:
    code, lines = run("workflows/quick.yaml")
    assert code == 0, lines
    assert lines[0] == "pass   smoke/answers#0  1/1 checks"
    note = "without a container, the agent could have read its tests"
    assert lines[1] == f"note  1 of 1 run was not isolated: {note}"
    assert lines[2] == "1 run: 1 passed, 0 failed, 0 errors."
    [results] = [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
    [saved] = ResultsStore(results).load_runs()
    assert [s.text for s in saved.trace[:2]] == [
        "Hello, what can you do?",
        "TODO: call your agent with 'Hello, what can you do?'",
    ]
    assert len(saved.trace) == 20  # the user's `otherwise` reply goes on until max_turns: 10
    assert [(s.check, s.passed) for s in saved.scores] == [("gives-an-answer", True)]


def test_a_failing_check_fails_the_run_and_the_command(eval_folder: Path) -> None:
    suite = eval_folder / "suites" / "smoke.yaml"
    suite.write_text(suite.read_text().replace("empty: false", "contains: churn"))
    code, lines = run("workflows/quick.yaml")
    assert code == 1
    assert lines[0] == "fail   smoke/answers#0  0/1 checks: gives-an-answer"


def test_an_adapter_that_cannot_be_loaded_is_an_error_line(eval_folder: Path) -> None:
    agent = eval_folder / "agents" / "my-agent.yaml"
    agent.write_text(agent.read_text().replace("python:adapter:Adapter", "python:adapter:Adaptor"))
    code, lines = run("workflows/quick.yaml")
    assert code == 1
    assert lines[0].startswith(
        "error  smoke/answers#0  entry 'python:adapter:Adaptor': module 'adapter' has no 'Adaptor'."
    )


def test_a_workflow_with_problems_runs_nothing(eval_folder: Path) -> None:
    workflow = eval_folder / "workflows" / "quick.yaml"
    workflow.write_text(workflow.read_text().replace("repeats: 1", "repeats: lots"))
    assert run("workflows/quick.yaml")[0] == 1
    assert not [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
