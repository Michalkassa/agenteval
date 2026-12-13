"""`agenteval new judge <name>` writes a starter judge word with every key explained (#169)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.judges.spec import read_judge
from agenteval.language.grammar import JUDGE_SETTINGS

EXAMPLE_CHECKS = Path(__file__).resolve().parents[3] / "examples" / "meta-statistician" / "checks"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    assert run("new", "project", "my-agent")[0] == 0
    return tmp_path


def run(*args: str) -> tuple[int, str]:
    result = CliRunner().invoke(app, list(args))
    return result.exit_code, result.output


def judge_words(path: Path) -> dict[str, dict[str, Any]]:
    """The words in a `define:` file whose body is a judge."""
    words: dict[str, dict[str, Any]] = YAML(typ="safe").load(path.read_text())["define"]
    return {name: word for name, word in words.items() if "judge" in word.get("body", {})}


def test_new_judge_writes_a_judge_word_named_after_the_file(project: Path) -> None:
    assert run("new", "judge", "checks/relevance") == (0, "wrote checks/relevance.yaml\n")
    [(name, word)] = judge_words(project / "checks" / "relevance.yaml").items()
    assert name == "relevance"
    assert word["is"] == "matcher"
    judge, problems = read_judge(word["body"]["judge"])
    assert problems == []
    assert judge is not None and judge.task and judge.criteria and judge.examples


def explained(key: str, lines: list[str]) -> bool:
    """`key:` is written, perhaps commented out, with a comment on its line or just above."""
    for number, line in enumerate(lines):
        if re.match(rf"\s*(# )?{key}:", line):
            return "#" in line.split(f"{key}:", 1)[1] or lines[number - 1].lstrip().startswith("#")
    return False


def test_every_judge_key_is_explained_in_the_file(project: Path) -> None:
    run("new", "judge", "checks/relevance")
    lines = (project / "checks" / "relevance.yaml").read_text().splitlines()
    assert [key for key in JUDGE_SETTINGS if not explained(key, lines)] == []


def test_the_file_it_writes_validates(project: Path) -> None:
    run("new", "judge", "checks/relevance")
    assert run("validate") == (0, "No problems in 2 files.\n")


def test_new_judge_will_not_overwrite_a_file(project: Path) -> None:
    (project / "checks").mkdir()
    (project / "checks" / "relevance.yaml").write_text("# mine\n")
    assert run("new", "judge", "checks/relevance") == (1, "checks/relevance.yaml already exists\n")
    assert (project / "checks" / "relevance.yaml").read_text() == "# mine\n"


def test_new_lists_judge_among_the_kinds_it_writes(project: Path) -> None:
    code, output = run("new", "recipe", "x")
    assert code == 2
    assert "judge" in output


def test_the_worked_example_has_a_judge_word_written_the_same_way() -> None:
    words = judge_words(EXAMPLE_CHECKS / "statistics.yaml")
    assert words, "statistics.yaml has no judge word"
    for word in words.values():
        judge, problems = read_judge(word["body"]["judge"])
        assert problems == []
        assert judge is not None and judge.task and len(judge.scale) > 2 and judge.examples
