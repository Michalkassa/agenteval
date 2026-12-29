"""The run record's `isolated`, in old results and in the report (design 9.5, 9.6)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agenteval.core.types import Run, RunRecord, Test
from agenteval.reporting.markdown import render
from agenteval.traces.store import ResultsStore


def make_run(number: int, isolated: bool | None) -> Run:
    test = Test(id="basic/leak", message="m", files=[], context={}, checks={})
    record = RunRecord(None, "q8", {}, None, 0, "0", isolated=isolated)
    return Run(f"basic/leak#{number}", test, {}, number, False, record)


def test_results_saved_before_the_field_existed_load_as_unknown(tmp_path: Path) -> None:
    store = ResultsStore(tmp_path)
    store.save_run(make_run(0, True))
    line = json.loads((tmp_path / "runs.jsonl").read_text())
    del line["record"]["isolated"]
    (tmp_path / "runs.jsonl").write_text(json.dumps(line) + "\n")
    [old] = store.load_runs()
    assert old.record.isolated is None


@pytest.mark.parametrize(
    ("isolated", "shown"),
    [([True], "yes"), ([False], "no"), ([None], "—"), ([True, False], "no, yes")],
)
def test_the_report_says_whether_the_runs_were_isolated(
    isolated: list[bool | None], shown: str
) -> None:
    runs = [make_run(n, value) for n, value in enumerate(isolated)]
    assert f"| isolated | {shown} |" in render("quick", runs).splitlines()
