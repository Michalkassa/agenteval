"""Each check's plain words are saved with the run, for the review page (design 8, 14)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from agenteval.core.types import Run, RunRecord, Test
from agenteval.traces.store import ResultsStore


def clock() -> datetime:
    return datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def make_run() -> Run:
    test = Test(
        id="churn/spots-leak",
        message="Build a churn model.",
        files=[],
        context={},
        checks={"names-the-leak": {"output": {"contains": "churn_date"}}},
    )
    record = RunRecord(None, None, {}, None, seed=0, framework_version="0")
    return Run("churn/spots-leak#0", test, {}, 0, False, record)


def test_plain_words_are_saved_and_read_back(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path / "results", "quick", clock=clock)
    run = make_run()
    words = {"names-the-leak": "Names churn_date in the answer."}
    run = replace(run, test=replace(run.test, descriptions=words))

    store.save_run(run)

    [again] = store.load_runs()
    assert again.test.descriptions == words


def test_runs_saved_before_plain_words_load_without_them(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path / "results", "quick", clock=clock)
    store.save_run(make_run())
    runs_file = next(store.root.rglob("runs.jsonl"))
    line = json.loads(runs_file.read_text(encoding="utf-8"))
    line["test"].pop("descriptions", None)
    runs_file.write_text(json.dumps(line) + "\n", encoding="utf-8")

    [again] = store.load_runs()

    assert again.test.descriptions == {}
