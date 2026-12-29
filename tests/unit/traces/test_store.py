"""The results store: every run on disk, never overwritten (design 9.5, 14)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.errors import Location
from agenteval.evaluation.matchers import match_all
from agenteval.traces.store import FORMAT, ResultsStore, StoreError

NOON = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)


def clock() -> datetime:
    return NOON


def make_run(
    run_id: str = "meta-statistician-basic/leakage/spots-leak#0", held_out: bool = False
) -> Run:
    test = Test(
        id="meta-statistician-basic/leakage/spots-leak",
        message="Train a churn model on customers.csv",
        files=[Path("data/customers.csv")],
        context={"deadline": "friday"},
        checks={"names-the-leak": {"output": {"contains": "churn_date"}}},
        held_out=held_out,
        tags=["leakage"],
        replace_tools={"read_file": "planted_read"},
        agent="agents/meta-statistician",
        review={"sample": 0.1},
        sources={
            "names-the-leak": Location(Path("suites/basic.yaml"), 12, 7, "tests.leakage.expect")
        },
    )
    return Run(
        id=run_id,
        test=test,
        setting={"agent.config.model": "q8"},
        repeat=0,
        is_control=False,
        record=RunRecord("abc123", "q8", {"model": "q8"}, "0", seed=7, framework_version="0.0.1"),
        trace=[
            Step("message", "user", text="Train a churn model on customers.csv"),
            Step("tool_call", "agent", tool="read_file", args={"path": "customers.csv"}, tokens=40),
            Step("tool_result", "agent", tool="read_file", result="success", text="id,churned"),
            Step("handoff", "agent", to="reviewer", from_="agent"),
            Step("message", "agent", text="churn_date leaks the target; AUC is 0.81.", seconds=1.5),
        ],
        files={"report.md": b"# Churn\nAUC 0.81\n", "out/model.pkl": b"\x80\x04\x95"},
        initial_files={"customers.csv": b"id,churned\n1,0\n"},
        state={"model": {"features": ["tenure"], "auc": 0.81}},
        scores=[
            Score("names-the-leak", True, 1.0, "contains 'churn_date'"),
            Score("cost", None, 0.0, "missing"),
        ],
    )


@pytest.fixture
def store(tmp_path: Path) -> ResultsStore:
    return ResultsStore.create(tmp_path / "results", "meta-statistician-quick", clock=clock)


def test_a_saved_run_reads_back_exactly(store: ResultsStore) -> None:
    run = make_run()
    store.save_run(run)
    [again] = store.load_runs()
    assert again == run


def test_a_control_run_reads_back_with_its_control(store: ResultsStore) -> None:
    store.save_run(replace(make_run(), is_control=True, control="agents/broken"))
    [again] = store.load_runs()
    assert (again.is_control, again.control) == (True, "agents/broken")


def test_a_run_saved_before_controls_were_named_has_none(store: ResultsStore) -> None:
    store.save_run(make_run())
    path = store.root / "runs.jsonl"
    line = json.loads(path.read_text())
    line.pop("control", None)
    path.write_text(json.dumps(line) + "\n")
    [again] = store.load_runs()
    assert again.control is None


# Characters `str.splitlines()` splits on, though they do not end a JSON line.
LINE_SEPARATORS = pytest.mark.parametrize(
    "separator", ["\u2028", "\u2029", "\u0085"], ids=["U+2028", "U+2029", "U+0085"]
)


@LINE_SEPARATORS
def test_a_line_separator_in_the_message_reads_back_exactly(
    store: ResultsStore, separator: str
) -> None:
    run = make_run()
    run.test.message = f"Train a model{separator}on customers.csv"
    store.save_run(run)
    assert store.load_runs() == [run]
    assert store.load_trace(run.id) == run


@LINE_SEPARATORS
def test_a_line_separator_in_the_trace_reads_back_exactly(
    store: ResultsStore, separator: str
) -> None:
    run = make_run()
    run.trace.append(Step("message", "agent", text=f"AUC is 0.81.{separator}Done."))
    store.save_run(run)
    assert store.load_runs() == [run]
    assert store.load_trace(run.id) == run


@LINE_SEPARATORS
def test_a_run_can_be_saved_after_one_with_a_line_separator(
    store: ResultsStore, separator: str
) -> None:
    first = make_run("run-0")
    first.test.message = f"Train a model{separator}on customers.csv"
    store.save_run(first)
    store.save_run(make_run("run-1"))
    assert [run.id for run in store.load_runs()] == ["run-0", "run-1"]


def test_a_reloaded_run_can_be_evaluated_again(store: ResultsStore) -> None:
    store.save_run(make_run())
    [again] = store.load_runs()
    answer = next(s.text for s in reversed(again.trace) if s.type == "message")
    assert match_all(answer, again.test.checks["names-the-leak"]["output"]).passed is True
    assert match_all(again.files["report.md"].decode(), {"contains": "AUC 0.81"}).passed is True


def test_the_layout_on_disk(store: ResultsStore) -> None:
    store.save_run(make_run())
    name = "meta-statistician-basic%2Fleakage%2Fspots-leak%230"
    assert store.root.name == "20261208-120000-meta-statistician-quick"
    assert (store.root / "traces" / f"{name}.jsonl").exists()
    assert (store.root / "files" / name / "out" / "model.pkl").read_bytes() == b"\x80\x04\x95"
    assert (store.root / "start" / name / "customers.csv").exists()
    line = json.loads((store.root / "runs.jsonl").read_text())
    assert line["format"] == FORMAT
    trace_lines = (store.root / "traces" / f"{name}.jsonl").read_text().splitlines()
    assert json.loads(trace_lines[0]) == {"format": FORMAT, "run": make_run().id}
    assert json.loads(trace_lines[4]) == {
        "type": "handoff",
        "actor": "agent",
        "to": "reviewer",
        "from": "agent",
    }


def test_runs_read_back_in_the_order_saved(store: ResultsStore) -> None:
    for n in range(3):
        store.save_run(make_run(f"run-{n}"))
    assert [run.id for run in store.load_runs()] == ["run-0", "run-1", "run-2"]


def test_a_new_results_folder_never_reuses_one(tmp_path: Path) -> None:
    first = ResultsStore.create(tmp_path, "quick", clock=clock)
    second = ResultsStore.create(tmp_path, "quick", clock=clock)
    assert first.root != second.root
    assert second.root.name == "20261208-120000-quick-2"


def test_saving_a_run_again_is_refused_and_changes_nothing(store: ResultsStore) -> None:
    store.save_run(make_run())
    before = (store.root / "runs.jsonl").read_text()
    with pytest.raises(StoreError, match="is already saved .*; results are never overwritten"):
        store.save_run(make_run())
    assert (store.root / "runs.jsonl").read_text() == before


def test_a_run_that_cannot_be_saved_leaves_nothing_behind(store: ResultsStore) -> None:
    run = make_run()
    run.files = {"../escape.txt": b"x"}
    with pytest.raises(StoreError, match="has a file outside its folder: '../escape.txt'"):
        store.save_run(run)
    assert not (store.root / "traces").exists()
    store.save_run(make_run())  # the id is still free


def test_state_that_is_not_json_is_refused(store: ResultsStore) -> None:
    run = make_run()
    run.state = {"when": datetime(2026, 1, 1)}
    with pytest.raises(StoreError, match="cannot be saved as JSON"):
        store.save_run(run)


def test_opening_a_held_out_trace_is_logged(store: ResultsStore) -> None:
    store.save_run(make_run("dev"))
    store.save_run(make_run("final", held_out=True))
    store.load_trace("dev", who="reviewer-1")
    store.load_runs()
    assert store.held_out_log() == []
    store.load_trace("final", who="reviewer-1")
    assert store.held_out_log() == [
        {
            "format": FORMAT,
            "run": "final",
            "test": "meta-statistician-basic/leakage/spots-leak",
            "who": "reviewer-1",
            "at": "2026-12-08T12:00:00+00:00",
        }
    ]


def test_running_held_out_tests_is_logged_alongside_opening_them(store: ResultsStore) -> None:
    store.save_run(make_run("final", held_out=True))
    store.log_held_out_run(["s/b", "s/a"], who="sam")
    store.load_trace("final", who="reviewer-1")
    at = "2026-12-08T12:00:00+00:00"
    assert store.held_out_log() == [
        {"format": FORMAT, "ran": ["s/b", "s/a"], "who": "sam", "at": at},
        {
            "format": FORMAT,
            "run": "final",
            "test": "meta-statistician-basic/leakage/spots-leak",
            "who": "reviewer-1",
            "at": at,
        },
    ]


def test_a_held_out_run_is_logged_under_the_login_name_by_default(
    store: ResultsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOGNAME", "sam")
    store.log_held_out_run(["s/a"])
    [entry] = store.held_out_log()
    assert entry["who"] == "sam"


def test_an_unknown_run_is_an_error(store: ResultsStore) -> None:
    with pytest.raises(StoreError, match="there is no run 'nope'"):
        store.load_trace("nope")


def test_results_from_a_newer_agenteval_are_refused(store: ResultsStore) -> None:
    store.save_run(make_run())
    path = store.root / "runs.jsonl"
    line = json.loads(path.read_text())
    path.write_text(json.dumps({**line, "format": FORMAT + 1}) + "\n")
    with pytest.raises(
        StoreError, match=f"written in results format {FORMAT + 1}.*Upgrade agenteval"
    ):
        store.load_runs()


def test_a_missing_trace_is_an_error(store: ResultsStore) -> None:
    store.save_run(make_run("r"))
    (store.root / "traces" / "r.jsonl").unlink()
    with pytest.raises(StoreError, match="the trace of run 'r' is missing"):
        store.load_runs()


@pytest.mark.parametrize("run_id", ["", ".", ".."])
def test_run_ids_that_name_no_file_are_refused(store: ResultsStore, run_id: str) -> None:
    with pytest.raises(StoreError, match="cannot be a run id"):
        store.save_run(make_run(run_id))
