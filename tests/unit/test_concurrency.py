"""Several runs at once, each with its own folder, adapter and seed (design 4.2, 14)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.planning.planner import seed_for
from agenteval.traces.store import ResultsStore

SLOW = """
import threading, time
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

LOCK = threading.Lock()
ACTIVE = [0]
MOST = [0]
SEEDS = []

class Adapter(BaseAdapter):
    def connect(self, env, config):
        SEEDS.append(env.seed)
        with LOCK:
            ACTIVE[0] += 1
            MOST[0] = max(MOST[0], ACTIVE[0])
    def respond(self, message):
        time.sleep(0.05)
        yield Step("message", "agent", text="done")
    def disconnect(self):
        with LOCK:
            ACTIVE[0] -= 1
"""


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    folder = repo / "eval"
    (folder / "adapter.py").write_text(SLOW)
    user = folder / "users" / "scripted.yaml"  # one turn per run keeps the test quick
    user.write_text(user.read_text().replace("max_turns: 10", "max_turns: 1"))
    yield folder
    sys.modules.pop("adapter", None)


def run(*args: str) -> tuple[int, list[str]]:
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml", "--repeats", "6", *args])
    return result.exit_code, result.output.splitlines()


def saved(folder: Path) -> list[str]:
    [results] = [p for p in (folder / "results").iterdir() if p.is_dir()]
    return [r.id for r in ResultsStore(results).load_runs()]


def test_runs_go_at_the_same_time_with_concurrency(eval_folder: Path) -> None:
    code, lines = run("--concurrency", "3")
    assert code == 0, lines
    assert sys.modules["adapter"].MOST[0] > 1
    assert sorted(saved(eval_folder)) == [f"smoke/answers#{n}" for n in range(6)]
    assert lines[-2:-1] == ["6 runs: 6 passed, 0 failed, 0 errors."]


def test_one_at_a_time_by_default(eval_folder: Path) -> None:
    assert run()[0] == 0
    assert sys.modules["adapter"].MOST[0] == 1


def test_each_run_gets_its_own_seed(eval_folder: Path) -> None:
    run("--concurrency", "2")
    seeds = sys.modules["adapter"].SEEDS
    assert sorted(seeds) == sorted(seed_for("smoke/answers", n) for n in range(6))


def test_concurrency_below_one_is_refused(eval_folder: Path) -> None:
    assert run("--concurrency", "0")[0] == 2
