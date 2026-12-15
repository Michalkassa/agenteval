"""validate finds a code judge in the project folder by itself, as `agenteval validate`
does, without the caller putting the folder on the Python path first (design 5, #56)."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from agenteval.language.validate import validate


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    eval_folder = tmp_path / "eval"
    (eval_folder / "suites").mkdir(parents=True)
    (eval_folder / "agenteval.yaml").write_text("project: p\n")
    (eval_folder / "own_checks.py").write_text(
        "class Tidy:\n    def judge(self, run):\n        raise NotImplementedError\n"
    )
    (eval_folder / "suites" / "basic.yaml").write_text(
        "group: basic\ntests:\n  t:\n    input:\n      message: Tidy up.\n"
        "    expect:\n      tidy:\n        code_judge: python:own_checks:Tidy\n"
    )
    monkeypatch.chdir(eval_folder)
    monkeypatch.setattr(sys, "path", list(sys.path))  # whatever validate adds goes after
    yield eval_folder
    sys.modules.pop("own_checks", None)


def test_a_code_judge_in_the_project_folder_is_found_without_the_cli(project: Path) -> None:
    problems, _ = validate()
    assert [p.message for p in problems] == []
