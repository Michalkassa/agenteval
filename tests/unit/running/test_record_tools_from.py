"""The run record says where a run's tool events came from: the agent's log or wrapped tools (#35)."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Run, RunRecord, Step, Test
from agenteval.reporting.markdown import render
from agenteval.running.record import make_record
from agenteval.traces.store import ResultsStore


class LogAdapter(BaseAdapter):
    """An adapter that reads its agent's tool calls from the agent's own log."""

    tools_from: str | None = "log"

    def connect(self, env: Any, config: dict[str, Any]) -> None:
        pass

    def respond(self, message: str) -> Iterable[Step]:
        return []

    def disconnect(self) -> None:
        pass


class PlainAdapter(LogAdapter):
    tools_from = None


def make_run(run_id: str, tools_from: str | None) -> Run:
    test = Test(id="basic/leak", message="m", files=[], context={}, checks={})
    record = RunRecord("3f9c2e1", "q8", {}, "1.2", 0, "0.0.1", tools_from=tools_from)
    return Run(run_id, test, {}, 0, False, record)


def test_the_record_says_the_tool_events_came_from_the_agent_s_log(tmp_path: Path) -> None:
    record = make_record(tmp_path, {}, LogAdapter(), seed=1)
    assert record.tools_from == "log"


def test_an_adapter_that_does_not_say_leaves_it_empty(tmp_path: Path) -> None:
    assert make_record(tmp_path, {}, PlainAdapter(), seed=1).tools_from is None
    assert make_record(tmp_path, {}, object(), seed=1).tools_from is None


def test_where_the_tool_events_came_from_is_saved_with_the_run(tmp_path: Path) -> None:
    store = ResultsStore(tmp_path / "results")
    store.save_run(make_run("basic/leak#0", "wrapped"))
    [again] = store.load_runs()
    assert again.record.tools_from == "wrapped"


def test_the_report_shows_where_the_tool_events_came_from() -> None:
    runs = [make_run("basic/leak#0", "log"), make_run("basic/leak#1", "wrapped")]
    assert "| tool calls from | log, wrapped |" in render("quick", runs).splitlines()
