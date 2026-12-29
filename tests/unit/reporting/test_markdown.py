"""The Markdown report (design 10)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.reporting.markdown import build, render
from agenteval.traces.store import ResultsStore

CHECKS: dict[str, Any] = {
    "names-the-leak": {"output": {}, "dimension": "correctness", "severity": "critical"},
    "polite": {"output": {}, "severity": "minor"},
}


def make_run(
    run_id: str, outcomes: tuple[bool | None, ...], explanation: str = "", **record: Any
) -> Run:
    test = Test(id=run_id.split("#")[0], message="m", files=[], context={}, checks=CHECKS)
    scores = [
        Score(name, o, 1.0 if o else 0.0, explanation or f"{name} said so")
        for name, o in zip(CHECKS, outcomes, strict=True)
    ]
    rec = RunRecord("3f9c2e1", "q8", {}, "1.2", 0, "0.0.1", **record)
    return Run(run_id, test, {}, 0, False, rec, scores=scores)


RUNS = [
    make_run("basic/leak#0", (True, True)),
    make_run("basic/leak#1", (False, None)),
    make_run("basic/leak#2", (True, False), changed_outside=["memory/notes.md"]),
]


def test_the_report() -> None:
    text = render("20261209-120000-quick", RUNS)
    lines = text.splitlines()
    assert lines[0] == "# 20261209-120000-quick"
    assert "3 runs, 1 setting." in lines
    assert (
        "| default | all | 3 | 2 | 0 | 67% (21%–94%) |" in lines
    )  # run 3 fails only a minor check
    # 2 passes in 3 runs of one test: 3 tries always include a pass, and never all pass
    assert (
        "| names-the-leak | 67% (21%–94%) | 0 | 100% (k=3) | 0% (k=3) | — (unconfirmed) |" in lines
    )
    assert "| correctness | 67% | 1 | — (unconfirmed) |" in lines
    assert "- `basic/leak#2`: changed files outside its folder: memory/notes.md" in lines
    assert "### `basic/leak#1` (default)" in lines  # the worst run comes first
    assert lines.index("### `basic/leak#1` (default)") < lines.index("### `basic/leak#2` (default)")
    assert "- names-the-leak: **fail**: names-the-leak said so" in lines
    assert "- polite: **error**: polite said so" in lines
    assert "Trace: [traces/basic%2Fleak%231.jsonl](traces/basic%252Fleak%25231.jsonl)" in lines
    assert "| agent commit | 3f9c2e1 |" in lines


def test_contaminated_runs_are_warned_about() -> None:
    reason = "contaminated: the agent read the tests or results (canary found in event 3)"
    text = render("r", [make_run("basic/leak#0", (None, None), reason)])
    assert f"- `basic/leak#0`: {reason}" in text.splitlines()


def test_no_runs() -> None:
    assert render("r", []) == "# r\n\nNo runs were saved.\n"


def test_build_writes_report_md_in_the_results_folder(tmp_path: Path) -> None:
    store = ResultsStore.create(tmp_path, "quick")
    for run in RUNS:
        store.save_run(run)
    path = build(store.root)
    assert path == store.root / "report.md"
    assert path.read_text().startswith(f"# {store.root.name}\n")


@pytest.fixture
def eval_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    yield repo / "eval"
    sys.modules.pop("adapter", None)


def test_run_writes_the_report_and_report_rewrites_it(eval_folder: Path) -> None:
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    [results] = [p for p in (eval_folder / "results").iterdir() if p.is_dir()]
    assert result.output.splitlines()[-1] == f"Report: {results / 'report.md'}"
    (results / "report.md").unlink()
    again = CliRunner().invoke(app, ["report", f"results/{results.name}"])
    assert again.exit_code == 0 and (results / "report.md").exists()
