"""validate checks each judge's reference file before any model is asked (design 6.16, #167)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agenteval.language.validate import validate


def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reference: str) -> Path:
    eval_folder = tmp_path / "eval"
    files = {
        "agenteval.yaml": "project: p\njudge:\n  model: llama3.1:8b\n",
        "answers/gt-01.md": "The refund window is 30 days.\n",
        "suites/basic.yaml": (
            "group: basic\ntests:\n  t:\n    input:\n      message: How long is the refund window?\n"
            "    expect:\n      same:\n        output:\n          judge:\n"
            "            criteria: Gives the same refund window as the reference answer.\n"
            f"            reference:\n              file: {reference}\n"
        ),
    }
    for name, text in files.items():
        (eval_folder / name).parent.mkdir(parents=True, exist_ok=True)
        (eval_folder / name).write_text(text)
    (tmp_path / "outside.md").write_text("not part of the project\n")
    monkeypatch.chdir(eval_folder)
    return eval_folder


def found() -> list[tuple[str, str, str | None]]:
    problems, _ = validate()
    return [(p.location.field, p.message, p.hint) for p in problems]


def test_a_reference_file_in_the_project_is_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, "answers/gt-01.md")
    assert found() == []


def test_a_missing_reference_file_is_a_problem_naming_the_closest_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, "answers/gt-1.md")
    assert found() == [
        (
            "tests.t.expect.same",
            "the reference file 'answers/gt-1.md' does not exist.",
            "Did you mean 'answers/gt-01.md'?",
        )
    ]


@pytest.mark.parametrize("reference", ["../outside.md", "{absolute}"])
def test_a_reference_file_outside_the_project_is_a_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reference: str
) -> None:
    reference = reference.format(absolute=tmp_path / "outside.md")
    project(tmp_path, monkeypatch, reference)
    assert found() == [
        (
            "tests.t.expect.same",
            (
                f"the reference file {reference!r} is outside the project; "
                "a judge reads only files in the project folder."
            ),
            None,
        )
    ]
