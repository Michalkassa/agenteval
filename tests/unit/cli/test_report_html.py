"""`agenteval run` and `agenteval report` write the HTML report beside the Markdown one."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

import pytest
from typer.testing import CliRunner

from agenteval.cli import app


@pytest.fixture
def failed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, list[str]]]:
    """The results folder of a run with a failing check, and what `agenteval run` printed."""
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    suite = repo / "eval" / "suites" / "smoke.yaml"
    suite.write_text(suite.read_text().replace("empty: false", "contains: churn"))
    result = CliRunner().invoke(app, ["run", "workflows/quick.yaml"])
    assert result.exit_code == 1, result.output
    [results] = [p for p in (repo / "eval" / "results").iterdir() if p.is_dir()]
    yield results, result.output.splitlines()
    sys.modules.pop("adapter", None)


def test_run_writes_both_reports_and_names_the_html_last(failed: tuple[Path, list[str]]) -> None:
    results, lines = failed
    assert lines[-2:] == [f"Report: {results / 'report.md'}", f"HTML: {results / 'report.html'}"]
    assert (results / "report.md").exists() and (results / "report.html").exists()


def test_report_writes_both_reports_again(failed: tuple[Path, list[str]]) -> None:
    results, _ = failed
    for name in ("report.md", "report.html"):
        (results / name).unlink(missing_ok=True)
    result = CliRunner().invoke(app, ["report", str(results)])
    assert result.exit_code == 0, result.output
    folder = f"results/{results.name}"  # printed from where the command works, as before
    assert result.output.splitlines() == [
        f"Report: {folder}/report.md",
        f"HTML: {folder}/report.html",
    ]
    assert (results / "report.md").exists() and (results / "report.html").exists()


def test_both_reports_hold_the_same_sections(failed: tuple[Path, list[str]]) -> None:
    results, _ = failed
    markdown = (results / "report.md").read_text(encoding="utf-8")
    page = (results / "report.html").read_text(encoding="utf-8")
    sections = re.findall(r"^## (.+)$", markdown, re.MULTILINE)
    assert "Failure examples" in sections
    assert re.findall(r"<h2[^>]*>(.*?)</h2>", page) == sections


def test_the_trace_link_leads_to_the_saved_trace(failed: tuple[Path, list[str]]) -> None:
    results, _ = failed
    page = (results / "report.html").read_text(encoding="utf-8")
    [link] = re.findall(r'href="(traces/[^"]+)"', page)
    assert (results / unquote(link)).is_file()
