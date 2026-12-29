"""`agenteval run` with a `smoke:` stage: a few tests first, and stop unless they pass."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.traces.store import ResultsStore
from unit.running.test_pipeline_controls import ADAPTER, write_agent

# The suite is called `smoke` too, so its ordinary ids also start with `smoke/`.
SUITE = """
group: smoke
tests:
  answers:
    input:
      message: Train a model
    expect:
      names-the-leak:
        output:
          contains: leak
  polite:
    input:
      message: Train a model
    expect:
      says-please:
        output:
          contains: please
"""
STOPPED = "A smoke run did not pass, so the other runs were not started."


@pytest.fixture
def smoke_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A project whose workflow runs `polite` as its smoke test, then both tests."""
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    folder = repo / "eval"
    (folder / "adapter.py").write_text(ADAPTER)
    (folder / "suites" / "smoke.yaml").write_text(SUITE)
    with (folder / "workflows" / "quick.yaml").open("a") as workflow:
        workflow.write("smoke:\n  tests:\n    - polite\n")
    yield folder
    sys.modules.pop("adapter", None)


def run(folder: Path, reply: str) -> tuple[int, list[str], list[str]]:
    """The exit code, the output's lines and the ids of the saved runs."""
    write_agent(folder, "my-agent", reply)
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    [results] = [p for p in (folder / "results").iterdir() if p.is_dir()]
    saved = [r.id for r in ResultsStore(results).load_runs()]
    return result.exit_code, result.output.splitlines(), saved


def test_a_failed_smoke_run_stops_the_command_before_the_other_runs(smoke_folder: Path) -> None:
    code, lines, saved = run(smoke_folder, "There is a leak")
    assert STOPPED in lines
    assert saved == ["smoke/smoke/polite#0"]
    assert code == 1


def test_smoke_runs_that_pass_come_first_then_every_run(smoke_folder: Path) -> None:
    code, lines, saved = run(smoke_folder, "There is a leak, please look")
    assert STOPPED not in lines
    assert saved == ["smoke/smoke/polite#0", "smoke/answers#0", "smoke/polite#0"]
    assert code == 0


def test_the_totals_count_only_the_main_runs(smoke_folder: Path) -> None:
    _, lines, _ = run(smoke_folder, "Look, please")
    assert "2 runs: 1 passed, 1 failed, 0 errors." in lines
