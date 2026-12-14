"""validate loads each `code_judge` a check names, so a misspelt or wrong one is found
before any run (design 5, #56)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from agenteval.language.validate import validate

JUDGES = """
from agenteval.core.types import Score


class Traceable:
    def judge(self, run):
        return Score("traceable", True, 1.0, "every number is traced")


class NotAJudge:
    pass
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    eval_folder = tmp_path / "eval"
    (eval_folder / "suites").mkdir(parents=True)
    (eval_folder / "agenteval.yaml").write_text("project: p\n")
    (eval_folder / "team_checks.py").write_text(JUDGES)
    monkeypatch.chdir(eval_folder)
    monkeypatch.syspath_prepend(str(eval_folder))  # as the CLI does for the project folder
    yield eval_folder
    sys.modules.pop("team_checks", None)


def found(project: Path, judge: str) -> list[tuple[str, str]]:
    (project / "suites" / "basic.yaml").write_text(
        "group: basic\ntests:\n  t:\n    input:\n      message: Report the AUC.\n"
        f"    expect:\n      traceable:\n        code_judge: {judge}\n"
    )
    problems, _ = validate()
    return [(p.location.field, p.message) for p in problems]


def test_a_code_judge_in_the_project_folder_is_fine(project: Path) -> None:
    assert found(project, "python:team_checks:Traceable") == []


@pytest.mark.parametrize(
    ("judge", "message"),
    [
        (
            "python:team_checks:Tracable",
            (
                "entry 'python:team_checks:Tracable': module 'team_checks' has no 'Tracable'. "
                "Did you mean 'Traceable'?"
            ),
        ),
        (
            "python:team_checks:NotAJudge",
            (
                "entry 'python:team_checks:NotAJudge' is not a judge: it has no 'judge' method. "
                "A judge needs 'judge' (design 5)."
            ),
        ),
        ("audit_numbers", "no judge is registered as 'audit_numbers'."),
    ],
)
def test_a_code_judge_that_cannot_be_loaded_is_a_problem_at_its_check(
    project: Path, judge: str, message: str
) -> None:
    assert found(project, judge) == [("tests.t.expect.traceable", message)]
