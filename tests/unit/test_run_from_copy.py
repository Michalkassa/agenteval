"""Running agenteval from its copy in an agent's eval folder (design 4.3)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "meta-statistician"


def requirements() -> list[str]:
    lines = (ROOT / "requirements.txt").read_text().splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def test_requirements_match_pyproject() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert sorted(requirements()) == sorted(project["dependencies"])


@pytest.fixture
def agent_repo(tmp_path: Path) -> Path:
    """An agent repository with the example in eval/ and agenteval at eval/agenteval."""
    repo = tmp_path / "my-agent"
    shutil.copytree(EXAMPLE, repo / "eval")
    (repo / "eval" / "agenteval").symlink_to(ROOT, target_is_directory=True)
    return repo


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def test_python_eval_agenteval_checks_the_eval_folder(agent_repo: Path, tmp_path: Path) -> None:
    for cwd, copy in [(agent_repo, "eval/agenteval"), (tmp_path, "my-agent/eval/agenteval")]:
        result = run(copy, "validate", cwd=cwd)
        assert (result.returncode, result.stdout) == (0, "No problems in 7 files.\n"), result.stderr


def test_project_still_wins(agent_repo: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    shutil.copy(EXAMPLE / "agents" / "meta-statistician.yaml", other)
    result = run("eval/agenteval", "--project", str(other), "validate", cwd=agent_repo)
    assert result.stdout == "No problems in 1 file.\n", result.stderr
