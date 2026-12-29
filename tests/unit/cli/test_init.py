"""`agenteval init` sets up an eval folder in an agent's repository (design 4.3)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.plugins.registry import load_entry

FILES = [
    ".gitkeep",
    "adapter.py",
    "agenteval.yaml",
    "my-agent.yaml",
    "quick.yaml",
    ".gitignore",
    "scripted.yaml",
    "smoke.yaml",
]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    return repo


class FakeEnvironment:
    """A run's folder that runs commands as they are, and keeps the ones it was given."""

    def __init__(self, workdir: Path):
        self.workdir = workdir
        self.commands: list[list[str]] = []

    def command(self, args: list[str]) -> list[str]:
        self.commands.append(args)
        return args


def run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, list(args))
    return result.exit_code, result.output


def test_init_writes_the_eval_folder(repo: Path) -> None:
    code, output = run("init")
    assert code == 0, output
    assert output.splitlines() == [
        "wrote 8 files in eval/",
        "next:",
        "  git clone --depth 1 https://github.com/Michalkassa/agenteval eval/agenteval",
        "  git -C eval/agenteval rev-parse HEAD > eval/agenteval/VERSION",
        "  rm -rf eval/agenteval/.git",
        "  fill in eval/adapter.py",
        "  python eval/agenteval validate",
    ]
    written = sorted(p for p in (repo / "eval").rglob("*") if p.is_file())
    assert sorted(p.name for p in written) == sorted(FILES)
    assert (repo / "eval" / "agenteval.yaml").read_text().startswith("project: my-agent\n")


def test_a_fresh_eval_folder_validates_and_plans(repo: Path) -> None:
    run("init")
    assert run("validate") == (0, "No problems in 5 files.\n")
    code, output = run("plan", "workflows/quick.yaml")
    assert code == 0, output
    assert "1 run: 1 test × 1 setting × 1 repeat = 1" in output


def test_the_adapter_template_runs(repo: Path) -> None:
    run("init")
    run("validate")  # puts eval/ on the Python path
    adapter = load_entry("python:adapter:Adapter", "adapter")()  # type: ignore[operator]
    adapter.start(FakeEnvironment(repo), {})
    [step] = adapter.send("Hello")
    assert step.text == "TODO: call your agent with 'Hello'"
    adapter.stop()
    sys.modules.pop("adapter", None)


def test_the_adapter_runs_the_agent_in_the_runs_folder(repo: Path) -> None:
    run("init")
    run("validate")
    adapter = load_entry("python:adapter:Adapter", "adapter")()  # type: ignore[operator]
    folder = repo / "run-folder"
    folder.mkdir()
    where = [sys.executable, "-c", "import os, sys; print(os.getcwd(), sys.argv[1])"]
    env = FakeEnvironment(folder)
    adapter.start(env, {"command": where})
    [step] = adapter.send("hi")
    assert step.text == f"{os.path.realpath(folder)} hi"
    assert env.commands == [[*where, "hi"]]  # so that it runs in a container, if there is one
    adapter.stop()
    adapter.start(
        FakeEnvironment(folder),
        {"command": [sys.executable, "-c", "import sys; sys.exit('no model')"]},
    )
    [step] = adapter.send("hi")
    assert (step.type, step.text) == ("error", "no model")
    adapter.stop()
    sys.modules.pop("adapter", None)


def test_init_twice_writes_nothing_and_says_why(repo: Path) -> None:
    run("init")
    (repo / "eval" / "adapter.py").write_text("# mine\n")
    code, output = run("init")
    assert code == 1
    assert "these files already exist, so nothing was written:" in output
    assert (repo / "eval" / "adapter.py").read_text() == "# mine\n"


def test_init_into_another_folder(repo: Path) -> None:
    assert run("init", "evaluation")[0] == 0
    assert (repo / "evaluation" / "agents" / "my-agent.yaml").exists()


def test_the_copy_commands_use_the_folder_given(repo: Path) -> None:
    code, output = run("init", "checks/evals")
    assert code == 0, output
    assert output.splitlines()[2:5] == [
        "  git clone --depth 1 https://github.com/Michalkassa/agenteval checks/evals/agenteval",
        "  git -C checks/evals/agenteval rev-parse HEAD > checks/evals/agenteval/VERSION",
        "  rm -rf checks/evals/agenteval/.git",
    ]


def test_the_adapter_has_no_line_over_100_characters_whatever_the_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "a-meta-statistician-for-network-intrusion-detection-" * 3  # 156 characters
    repo = tmp_path / name
    repo.mkdir()
    monkeypatch.chdir(repo)
    assert run("init")[0] == 0
    lines = (repo / "eval" / "adapter.py").read_text().splitlines()
    assert [line for line in lines if len(line) > 100] == []
    assert run("validate")[0] == 0
