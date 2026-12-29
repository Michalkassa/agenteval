"""`agenteval baseline`: where it writes the baseline, and what it says when it can't."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.traces.store import ResultsStore


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project folder; commands run from its `results` folder."""
    (tmp_path / "agenteval.yaml").touch()
    (tmp_path / "results").mkdir()
    monkeypatch.chdir(tmp_path / "results")
    monkeypatch.setattr(sys, "path", list(sys.path))
    return tmp_path


def save(folder: Path, run_id: str = "t#0", control: str | None = None) -> None:
    test = Test("t", "m", [], {}, {"leak": {"output": {}}})
    record = RunRecord(None, None, {}, None, 0, "0")
    scores = [Score("leak", True, 0.0, "")]
    folder.mkdir(exist_ok=True)
    ResultsStore(folder).save_run(
        Run(run_id, test, {}, 0, control is not None, record, scores=scores, control=control)
    )


def run_baseline(monkeypatch: pytest.MonkeyPatch, project: Path, *args: str) -> Any:
    monkeypatch.chdir(project / "results")  # a command leaves the project as current folder
    return CliRunner().invoke(app, ["baseline", *args])


def test_it_writes_the_named_baseline_in_the_project_folder(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(project / "results" / "good")
    for args, name in [(["good"], "main"), (["good", "release"], "release")]:
        result = run_baseline(monkeypatch, project, *args)
        assert (result.exit_code, result.stdout) == (0, f"wrote baseline/{name}.json from good\n")
        assert (project / "baseline" / f"{name}.json").is_file()


def test_a_missing_results_folder_is_an_error(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = run_baseline(monkeypatch, project, "nowhere")
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr == "nowhere: there is no results folder here.\n"


def test_results_without_a_real_run_are_an_error_and_write_nothing(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(project / "results" / "empty", "smoke/t#0")
    save(project / "results" / "empty", "t#0", control="broken")
    result = run_baseline(monkeypatch, project, "empty")
    assert (result.exit_code, result.stdout) == (1, "")
    assert "empty" in result.stderr
    assert not (project / "baseline").exists()
