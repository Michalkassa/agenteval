"""A run that changes files outside its folder is warned about (design 9.6)."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.running.fingerprint import changed, fingerprint
from agenteval.traces.store import ResultsStore

REMEMBERS = '''
from pathlib import Path
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

class Adapter(BaseAdapter):
    """Keeps notes in the agent's repository, where the next run would find them."""
    def connect(self, env, config):
        self.notes = Path(__file__).resolve().parent.parent / "memory" / "notes.md"
    def respond(self, message):
        self.notes.parent.mkdir(exist_ok=True)
        with self.notes.open("a") as notes:
            notes.write(f"asked: {message}\\n")
        yield Step("message", "agent", text="noted")
    def disconnect(self):
        pass
'''


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for name in [
        "runner.py",
        "eval/results/r.jsonl",
        ".git/HEAD",
        ".venv/lib/x.py",
        "src/__pycache__/a.pyc",
    ]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x")
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("home = /usr")
    (tmp_path / "env2").mkdir()
    (tmp_path / "env2" / "pyvenv.cfg").write_text("home = /usr")
    return tmp_path


def test_what_the_fingerprint_looks_at(repo: Path) -> None:
    assert list(fingerprint(repo, leave_out=repo / "eval")) == ["runner.py"]


def test_added_removed_and_changed_files(repo: Path) -> None:
    before = fingerprint(repo, leave_out=repo / "eval")
    (repo / "memory.md").write_text("new")
    (repo / "runner.py").write_text("changed, and longer")
    after = fingerprint(repo, leave_out=repo / "eval")
    assert changed(before, after) == ["memory.md", "runner.py"]
    (repo / "memory.md").unlink()
    assert changed(after, fingerprint(repo, leave_out=repo / "eval")) == ["memory.md"]


def test_a_new_modification_time_counts(repo: Path) -> None:
    before = fingerprint(repo, leave_out=repo / "eval")
    os.utime(repo / "runner.py", ns=(1, 1))
    assert changed(before, fingerprint(repo, leave_out=repo / "eval")) == ["runner.py"]


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    (repo / "eval" / "adapter.py").write_text(REMEMBERS)
    yield repo / "eval"
    sys.modules.pop("adapter", None)


def test_a_run_that_keeps_notes_in_the_repository_is_warned_about(eval_folder: Path) -> None:
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    lines = result.output.splitlines()
    assert (
        lines[0]
        == "warning  smoke/answers#0  the run changed files outside its folder: memory/notes.md"
    )
    assert lines[1].startswith("pass ")  # a warning, not a failure
    [results] = [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
    [saved] = ResultsStore(results).load_runs()
    assert saved.record.changed_outside == ["memory/notes.md"]
