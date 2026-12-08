"""Finding the project folder from anywhere in the agent's repository (design 4.3, 12)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.language.project import find_project

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"


@pytest.fixture
def agent_repo(tmp_path: Path) -> Path:
    """An agent's repository with the example as its eval folder."""
    repo = tmp_path / "my-agent"
    shutil.copytree(EXAMPLE, repo / "eval")
    (repo / "eval" / "agenteval.yaml").write_text("project: meta-statistician\n")
    (repo / "runner.py").write_text("")
    return repo


def run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, list(args))
    return result.exit_code, result.output


def test_find_project_walks_up_to_agenteval_yaml(agent_repo: Path) -> None:
    eval_folder = agent_repo / "eval"
    assert find_project(eval_folder / "suites") == eval_folder.resolve()
    assert find_project(eval_folder) == eval_folder.resolve()
    assert find_project(agent_repo) == eval_folder.resolve()  # from the agent's root
    assert (
        find_project(agent_repo, explicit=eval_folder / "suites")
        == (eval_folder / "suites").resolve()
    )


def test_without_agenteval_yaml_the_working_folder_is_the_project(tmp_path: Path) -> None:
    assert find_project(tmp_path) == tmp_path.resolve()


@pytest.mark.parametrize("where", [".", "eval", "eval/suites"])
def test_validate_and_plan_give_the_same_answer_from_anywhere(
    agent_repo: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    monkeypatch.chdir(agent_repo / where)
    assert run("validate") == (0, "No problems in 8 files.\n")
    code, output = run("plan", "workflows/quick.yaml")
    assert code == 0, output
    assert output.startswith("Plan for meta-statistician-quick (workflows/quick.yaml)")


def test_a_path_typed_from_the_agents_root_still_works(
    agent_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(agent_repo)
    code, output = run("plan", "eval/workflows/quick.yaml")
    assert code == 0, output
    assert "(workflows/quick.yaml)" in output.splitlines()[0]


def test_project_names_the_folder_outright(
    agent_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run("--project", str(agent_repo / "eval"), "validate") == (
        0,
        "No problems in 8 files.\n",
    )
    code, output = run("--project", "nowhere", "validate")
    assert code == 2
    assert "--project nowhere: there is no such folder" in output
