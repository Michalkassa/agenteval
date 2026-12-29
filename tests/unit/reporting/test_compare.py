"""`agenteval compare`: the Markdown for two results folders, and the command (design 12)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.metrics.win_rate import Tally, WinRate
from agenteval.reporting.compare import compare, preference
from agenteval.traces.store import ResultsStore

HEADER = """\
| Check | Pairs | Before | After | Change | p | |
| --- | --- | --- | --- | --- | --- | --- |
"""
SHOWN = f"""\
# 20261210-090000-quick → 20261211-090000-quick

8 pairs of runs. Only in the first: 1. Only in the second: 0.

{HEADER}\
| **every check** | 8 | 0% | 100% | +100 | 0.008 | better |
| names-the-leak | 8 | 0% | 100% | +100 | 0.016 | better |
| polite | 8 | 100% | 100% | 0 | 1.000 | no clear difference |
"""


def save(tmp_path: Path, day: int, first: int = 0, **outcomes: list[bool]) -> Path:
    """A results folder with one run per repeat, counted from `first`."""
    now = datetime(2026, 12, day, 9, tzinfo=UTC)
    store = ResultsStore.create(tmp_path / "results", "quick", clock=lambda: now)
    names = [name.replace("_", "-") for name in outcomes]
    test = Test("basic/leak", "Hello.", [], {}, {name: {"output": {}} for name in names})
    for repeat, row in enumerate(zip(*outcomes.values(), strict=True), start=first):
        record = RunRecord(None, None, {}, None, 0, "0")
        scores = [Score(name, ok, 0.0, "") for name, ok in zip(names, row, strict=True)]
        store.save_run(Run(f"{test.id}#{repeat}", test, {}, repeat, False, record, scores=scores))
    return store.root


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    a = save(tmp_path, 10, names_the_leak=[False] * 9, polite=[True] * 9)
    b = save(tmp_path, 11, names_the_leak=[True] * 8, polite=[True] * 8)
    return a, b


def run_compare(*args: object) -> Any:
    return CliRunner().invoke(app, ["compare", *map(str, args)])


def test_the_comparison_is_a_markdown_table(folders: tuple[Path, Path]) -> None:
    assert compare(*folders) == SHOWN


def test_changes_are_signed_and_rounded_and_a_tiny_p_is_below_0_001(tmp_path: Path) -> None:
    a = save(tmp_path, 10, leak=[False] * 12, polite=[True] * 12)
    b = save(tmp_path, 11, leak=[True] * 12, polite=[False] * 4 + [True] * 8)
    assert compare(a, b).endswith(
        HEADER + "| **every check** | 12 | 0% | 67% | +67 | 0.008 | better |\n"
        "| leak | 12 | 0% | 100% | +100 | <0.001 | better |\n"
        "| polite | 12 | 100% | 67% | -33 | 0.125 | no clear difference |\n"
    )


def test_one_pair_is_in_the_singular(tmp_path: Path) -> None:
    a, b = save(tmp_path, 10, leak=[True]), save(tmp_path, 11, leak=[True])
    assert "\n1 pair of runs. Only in the first: 0." in compare(a, b)


def test_the_command_prints_it_and_exits_0_even_when_worse(folders: tuple[Path, Path]) -> None:
    better, worse = run_compare(*folders), run_compare(*reversed(folders))
    assert (better.exit_code, better.stdout) == (0, SHOWN)
    assert worse.exit_code == 0
    assert "| names-the-leak | 8 | 100% | 0% | -100 | 0.016 | worse |" in worse.stdout


@pytest.mark.parametrize("missing", ["nowhere", "empty"])
@pytest.mark.parametrize("position", [0, 1])
def test_a_folder_without_results_is_an_error(
    folders: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    missing: str,
    position: int,
) -> None:
    (tmp_path / "empty").mkdir()
    monkeypatch.chdir(tmp_path)
    args: list[object] = [*folders]
    args[position] = missing
    result = run_compare(*args)
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr == f"{missing}: there is no results folder here.\n"


def test_results_with_no_runs_in_common_are_an_error(tmp_path: Path) -> None:
    a, b = save(tmp_path, 10, leak=[True]), save(tmp_path, 11, first=5, leak=[True])
    result = run_compare(a, b)
    assert (result.exit_code, result.stdout) == (1, "")
    assert "no test and repeat in both" in result.stderr


def test_the_preferences_of_a_judge_are_a_markdown_table() -> None:
    found = WinRate(
        overall=Tally(name="every test", wins=3, ties=1, losses=0, errors=2),
        tests=[
            Tally(name="basic/leak", wins=3, ties=1, losses=0, errors=0),
            Tally(name="basic/polite", wins=0, ties=0, losses=0, errors=2),
        ],
        only_a=0,
        only_b=0,
    )
    assert preference("clearer", found) == (
        "## Which answers does clearer prefer?\n\n"
        "| Test | First wins | Ties | Second wins | Errors | Win rate of the first (95% CI) |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| **every test** | 3 | 1 | 0 | 2 | 88% (40%–99%) |\n"
        "| basic/leak | 3 | 1 | 0 | 0 | 88% (40%–99%) |\n"
        "| basic/polite | 0 | 0 | 0 | 2 | — |\n"
    )
