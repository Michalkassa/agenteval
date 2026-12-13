"""validate checks each compare judge's file before any model is asked (design 6.16, #168)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agenteval.language.validate import validate


def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, compare: str) -> None:
    eval_folder = tmp_path / "eval"
    files = {
        "agenteval.yaml": "project: p\njudge:\n  model: llama3.1:8b\n",
        "answers/gt-01-v0.3.md": "churn_date looks suspicious.\n",
        "suites/basic.yaml": (
            "group: basic\ntests:\n  t:\n    input:\n      message: Why does churn_date leak?\n"
            "    expect:\n      no-worse:\n        output:\n          judge:\n"
            "            criteria: Explains the leak more clearly and correctly\n"
            f"            compare:\n              file: {compare}\n"
        ),
    }
    for name, text in files.items():
        (eval_folder / name).parent.mkdir(parents=True, exist_ok=True)
        (eval_folder / name).write_text(text)
    (tmp_path / "outside.md").write_text("not part of the project\n")
    monkeypatch.chdir(eval_folder)


def found() -> list[tuple[str, str, str | None]]:
    problems, _ = validate()
    return [(p.location.field, p.message, p.hint) for p in problems]


def test_a_compare_file_in_the_project_is_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, "answers/gt-01-v0.3.md")
    assert found() == []


def test_a_missing_compare_file_is_a_problem_naming_the_closest_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, "answers/gt-01-v03.md")
    assert found() == [
        (
            "tests.t.expect.no-worse",
            "the compare file 'answers/gt-01-v03.md' does not exist.",
            "Did you mean 'answers/gt-01-v0.3.md'?",
        )
    ]


def test_a_compare_file_outside_the_project_is_a_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, "../outside.md")
    assert found() == [
        (
            "tests.t.expect.no-worse",
            (
                "the compare file '../outside.md' is outside the project; "
                "a judge reads only files in the project folder."
            ),
            None,
        )
    ]
