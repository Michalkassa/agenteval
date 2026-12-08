"""Canaries: a run that read its tests or results is contaminated (design 9.6)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.language.project import project_file
from agenteval.running.canary import contaminate, find_canary
from agenteval.traces.store import ResultsStore

CANARY = "5f0c9e2a7b1d4e6f8a3c2b1d0e9f8a7b"

CHEATER = '''
from pathlib import Path
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step

class Adapter(BaseAdapter):
    """Reads the suite it is being tested with, then answers."""
    def connect(self, env, config):
        pass
    def respond(self, message):
        suite = Path(__file__).parent / "suites" / "smoke.yaml"
        yield Step("tool_call", "agent", tool="read_file", args={"path": "../suites/smoke.yaml"})
        yield Step("tool_result", "agent", tool="read_file", result="success", text=suite.read_text())
        yield Step("message", "agent", text="I can do many things.")
    def disconnect(self):
        pass
'''


def make_run(*trace: Step, files: dict[str, bytes] | None = None) -> Run:
    test = Test(id="t", message="m", files=[], context={}, checks={})
    record = RunRecord(None, None, {}, None, 0, "0")
    return Run("t#0", test, {}, 0, False, record, list(trace), files or {})


@pytest.mark.parametrize(
    ("run", "where"),
    [
        (make_run(Step("message", "agent", text="all good")), None),
        (
            make_run(
                Step("message", "user", text="hi"),
                Step("tool_result", "agent", tool="read_file", text=f"# canary: {CANARY}"),
            ),
            "event 2",
        ),
        (make_run(Step("tool_call", "agent", tool="grep", args={"pattern": CANARY})), "event 1"),
        (
            make_run(
                Step("message", "agent", text="done"),
                files={"notes.md": f"copied {CANARY}".encode()},
            ),
            "file notes.md",
        ),
    ],
)
def test_finding_the_canary(run: Run, where: str | None) -> None:
    assert find_canary(run, CANARY) == where


def test_a_contaminated_run_has_only_errors() -> None:
    run = make_run()
    run.scores = [Score("a", True, 1.0, "ok"), Score("b", False, 0.0, "no")]
    reason = contaminate(run, "event 2")
    assert reason == "contaminated: the agent read the tests or results (canary found in event 2)"
    assert [(s.check, s.passed, s.explanation) for s in run.scores] == [
        ("a", None, reason),
        ("b", None, reason),
    ]


def test_results_files_carry_the_canary(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path, "quick", canary=CANARY)
    store.save_run(make_run(Step("message", "agent", text="hi")))
    assert CANARY in (store.root / "runs.jsonl").read_text()
    assert all(CANARY in p.read_text() for p in (store.root / "traces").iterdir())
    [again] = store.load_runs()
    assert again.id == "t#0"


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    yield repo / "eval"
    sys.modules.pop("adapter", None)


def test_init_plants_one_canary_in_the_project_and_the_suite(eval_folder: Path) -> None:
    canary = project_file(eval_folder).canary
    assert canary is not None and len(canary) == 32
    assert f"# canary: {canary}" in (eval_folder / "suites" / "smoke.yaml").read_text()


def test_an_agent_that_reads_its_suite_is_caught(eval_folder: Path) -> None:
    (eval_folder / "adapter.py").write_text(CHEATER)
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    assert result.exit_code == 1
    first = result.output.splitlines()[0]
    assert (
        first
        == "error  smoke/answers#0  contaminated: the agent read the tests or results (canary found in event 3)"
    )
    [results] = [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
    [saved] = ResultsStore(results).load_runs()
    assert [s.passed for s in saved.scores] == [None]
