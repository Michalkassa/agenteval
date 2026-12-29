"""`agenteval report --baseline`: the comparison in the report, and a folder without results."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from unit.reporting.test_compare import save


@pytest.mark.parametrize("first", [0, 5])  # 5: no repeat in common, which is not an error
def test_the_report_is_written_with_the_comparison(tmp_path: Path, first: int) -> None:
    before, after = save(tmp_path, 10, leak=[True]), save(tmp_path, 11, first=first, leak=[True])
    result = CliRunner().invoke(app, ["report", str(after), "--baseline", str(before)])
    shown = f"Report: {after / 'report.md'}\nHTML: {after / 'report.html'}\n"
    assert (result.exit_code, result.stdout) == (0, shown)
    assert f"\n## Compared with {before.name}\n" in (after / "report.md").read_text("utf-8")


@pytest.mark.parametrize("missing", ["nowhere", "empty"])
def test_a_baseline_without_results_is_an_error(tmp_path: Path, missing: str) -> None:
    results = save(tmp_path, 11, leak=[True])
    (tmp_path / "empty").mkdir()
    typed = f"{results}/../../{missing}"  # shown as typed, not tidied up
    result = CliRunner().invoke(app, ["report", str(results), "--baseline", typed])
    assert (result.exit_code, result.stdout) == (1, "")
    assert result.stderr == f"{typed}: there is no results folder here.\n"
