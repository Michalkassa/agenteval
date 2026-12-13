"""The run record (design 9.5)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agenteval import __version__
from agenteval.adapters.base import BaseAdapter
from agenteval.running.record import agent_commit, make_record


class Adapter(BaseAdapter):
    version = "1.2"

    def connect(self, env, config):  # type: ignore[no-untyped-def]
        pass

    def respond(self, message):  # type: ignore[no-untyped-def]
        return []

    def disconnect(self):  # type: ignore[no-untyped-def]
        pass


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "runner.py").write_text("print('hi')\n")
    git(repo, "add", ".")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "first")
    return repo


def test_the_record_says_exactly_what_ran(repo: Path) -> None:
    record = make_record(repo, {"model": "qwen3.5:9b", "reviewer": "on"}, Adapter(), seed=7)
    assert record.agent_commit == git(repo, "rev-parse", "HEAD")
    assert record.model == "qwen3.5:9b"
    assert record.config == {"model": "qwen3.5:9b", "reviewer": "on"}
    assert (record.adapter_version, record.seed, record.framework_version) == (
        "1.2",
        7,
        __version__,
    )


def test_uncommitted_changes_are_marked(repo: Path) -> None:
    (repo / "runner.py").write_text("print('changed')\n")
    assert agent_commit(repo) == git(repo, "rev-parse", "HEAD") + "+dirty"


def test_new_untracked_files_do_not_count_as_changes(repo: Path) -> None:
    (repo / "notes.txt").write_text("scratch")
    assert agent_commit(repo) == git(repo, "rev-parse", "HEAD")


def test_outside_git_there_is_no_commit(tmp_path: Path) -> None:
    assert agent_commit(tmp_path) is None
    assert make_record(tmp_path, {}, object(), seed=1).model is None
