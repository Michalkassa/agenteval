"""`agenteval report <results> --baseline <earlier> --judge <word>`: the win rate in the report (#171).

The project, its words and its stub judge server are those of `agenteval compare --judge`.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from unit.cli import test_compare_judge as compare_judge

project = compare_judge.project
requests = compare_judge.requests

HEADING = "Which answers does clearer-than prefer?"


def report_on_b(*options: str) -> Any:
    return CliRunner().invoke(app, ["report", "b", *options])


def written(project: Path) -> list[str]:
    return sorted(path.name for path in (project / "b").glob("report.*"))


def test_the_report_holds_what_compare_prints_before_the_summary(project: Path) -> None:
    printed = compare_judge.compare_with("clearer-than").stdout
    result = report_on_b("--baseline", "a", "--judge", "clearer-than")
    assert result.exit_code == 0, result.output
    assert result.stdout == "Report: b/report.md\nHTML: b/report.html\n"
    sections = printed.removeprefix("# a → b\n\n")
    assert f"\n## {HEADING}\n" in sections
    markdown = (project / "b" / "report.md").read_text("utf-8")
    assert f"\n\n## Compared with a\n\n{sections}\n## Summary\n" in markdown


def test_the_baseline_is_the_first_set(project: Path) -> None:
    result = report_on_b("--baseline", "a", "--judge", "clearer-than")  # the judge prefers `a`
    assert result.exit_code == 0, result.output
    markdown = (project / "b" / "report.md").read_text("utf-8")
    assert "| basic/leak | 1 | 0 | 0 | 0 | 100% (21%–100%) |\n" in markdown


def test_the_html_report_holds_the_section_too(project: Path) -> None:
    result = report_on_b("--baseline", "a", "--judge", "clearer-than")
    assert result.exit_code == 0, result.output
    page = (project / "b" / "report.html").read_text("utf-8")
    headings = re.findall(r"<h2[^>]*>(.*?)</h2>", page)
    assert headings[:3] == ["Compared with a", HEADING, "Summary"]


def test_without_a_judge_there_is_no_such_section(
    project: Path, requests: list[dict[str, Any]]
) -> None:
    result = report_on_b("--baseline", "a")
    assert (result.exit_code, requests) == (0, [])
    assert "Which answers" not in (project / "b" / "report.md").read_text("utf-8")


def test_a_judge_without_a_baseline_is_an_error(
    project: Path, requests: list[dict[str, Any]]
) -> None:
    result = report_on_b("--judge", "clearer-than")
    assert (result.exit_code, result.stdout, requests) == (1, "", [])
    assert "--baseline" in result.stderr
    assert written(project) == []


@pytest.mark.parametrize("word", ["clearer-then", "polite", "says-hello"])
def test_a_word_that_cannot_compare_is_the_same_error_as_in_compare(
    project: Path, requests: list[dict[str, Any]], word: str
) -> None:
    expected = compare_judge.compare_with(word)
    result = report_on_b("--baseline", "a", "--judge", word)
    assert (result.exit_code, result.stdout, requests) == (1, "", [])
    assert result.stderr == expected.stderr
    assert written(project) == []


def test_without_a_judge_model_it_is_the_same_error_as_in_compare(
    project: Path, requests: list[dict[str, Any]]
) -> None:
    settings = project / "agenteval.yaml"
    settings.write_text(settings.read_text().replace("  model: llama3.1:8b\n", ""))
    expected = compare_judge.compare_with("clearer-than")
    result = report_on_b("--baseline", "a", "--judge", "clearer-than")
    assert (result.exit_code, result.stdout, requests) == (1, "", [])
    assert result.stderr == expected.stderr
    assert written(project) == []
