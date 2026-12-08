"""`agenteval.yaml`, the project file (design 4.3)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.errors import format_problems
from agenteval.language.loader import load_file
from agenteval.language.schema import ProjectFile
from agenteval.language.validate import validate


def test_a_project_file_loads_with_its_defaults(tmp_path: Path) -> None:
    path = tmp_path / "agenteval.yaml"
    path.write_text("project: meta-statistician\n")
    loaded = load_file(path)
    assert loaded.kind == "project"
    assert loaded.model == ProjectFile(
        project="meta-statistician", agent_root="..", results="results"
    )


def test_validate_checks_the_project_file_with_a_did_you_mean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "agenteval.yaml").write_text("project: p\nagent_rot: ..\n")
    monkeypatch.chdir(tmp_path)
    problems, _ = validate()
    assert format_problems(problems).splitlines()[1].strip() == (
        "'agent_rot' is not a keyword here. Did you mean 'agent_root'?"
    )


def test_new_project_writes_agenteval_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["new", "project", "my-agent"])
    assert result.exit_code == 0, result.output
    assert result.output == "wrote agenteval.yaml\n"
    model = load_file(tmp_path / "agenteval.yaml").model
    assert isinstance(model, ProjectFile) and model.project == "my-agent"
