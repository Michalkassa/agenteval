"""`agenteval replay`: which run it opens, and what it says when it can't."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run, RunRecord, Step, Test
from agenteval.traces.store import ResultsStore

SHOWN = "smoke/answers#0 (default): 1 event\n\n1/1  user  message\n  Hello."


@pytest.fixture
def store(tmp_path: Path) -> ResultsStore:
    """Two held-out runs, saved out of alphabetical order."""
    store = ResultsStore.create(tmp_path / "results", "quick")
    for test_id in ("smoke/answers", "basic/leak"):
        test = Test(test_id, "Hello.", files=[], context={}, checks={}, held_out=True)
        record = RunRecord(None, "q8", {}, None, 0, "0.0.1")
        step = Step("message", "user", text="Hello.")
        store.save_run(Run(f"{test_id}#0", test, {}, 0, False, record, trace=[step]))
    return store


def run_replay(*args: object) -> Any:
    return CliRunner().invoke(app, ["replay", *map(str, args)])


@pytest.mark.parametrize("flags", [[], ["--all"]])
def test_a_run_is_named_by_its_folder_and_id(store: ResultsStore, flags: list[str]) -> None:
    result = run_replay(store.root, "smoke/answers#0", *flags)
    assert result.exit_code == 0, result.output
    assert result.stdout.rstrip("\n") == SHOWN


def test_a_run_is_named_by_its_trace_file(store: ResultsStore) -> None:
    result = run_replay(store.root / "traces" / "smoke%2Fanswers%230.jsonl")
    assert result.exit_code == 0, result.output
    assert result.stdout.rstrip("\n") == SHOWN
    assert [entry["run"] for entry in store.held_out_log()] == ["smoke/answers#0"]


def test_a_folder_alone_lists_its_runs_without_opening_them(store: ResultsStore) -> None:
    result = run_replay(store.root)
    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == ["smoke/answers#0", "basic/leak#0"]
    assert store.held_out_log() == []


@pytest.mark.parametrize("missing", ["nowhere", "traces/nothing%230.jsonl"])
def test_a_path_that_does_not_exist_is_an_error(store: ResultsStore, missing: str) -> None:
    path = store.root / missing
    result = run_replay(path)
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr.strip() == f"{path}: there is no results folder or trace here."


def test_a_run_id_that_is_not_in_the_results_is_an_error(store: ResultsStore) -> None:
    result = run_replay(store.root, "smoke/other#0")
    assert (result.exit_code, result.stdout) == (1, "")
    assert "smoke/other#0" in result.stderr
