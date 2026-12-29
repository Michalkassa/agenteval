"""The judge model, set once in `agenteval.yaml` and overridden on a check (design 6.16, #165)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.errors import format_problems
from agenteval.judges import spec
from agenteval.judges.spec import read_judge
from agenteval.language.project import project_file
from agenteval.language.validate import validate

PASTED_KEY = "sk-proj-4f9a8b7c6d5e"


def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> Path:
    (tmp_path / "agenteval.yaml").write_text(text)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_a_project_without_judge_settings_still_loads(tmp_path: Path) -> None:
    (tmp_path / "agenteval.yaml").write_text("project: p\n")
    assert project_file(tmp_path).judge is None


def test_a_judge_model_alone_talks_to_ollama_by_default(tmp_path: Path) -> None:
    (tmp_path / "agenteval.yaml").write_text("project: p\njudge:\n  model: llama3.1:8b\n")
    judge = project_file(tmp_path).judge
    assert judge is not None
    assert (judge.model, judge.url, judge.api_key_env) == (
        "llama3.1:8b",
        "http://localhost:11434/v1",
        None,
    )


def test_an_unknown_judge_setting_names_the_closest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, "project: p\njudge:\n  modle: llama3.1:8b\n")
    problems, _ = validate()
    assert [(p.location.field, p.message, p.hint) for p in problems] == [
        ("judge.modle", "'modle' is not a keyword here.", "Did you mean 'model'?")
    ]


def test_a_key_pasted_into_api_key_env_is_a_problem_that_does_not_repeat_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, f"project: p\njudge:\n  api_key_env: {PASTED_KEY}\n")
    problems, _ = validate()
    assert [(p.location.field, p.message) for p in problems] == [
        (
            "judge.api_key_env",
            (
                "api_key_env names the environment variable that holds the key, "
                "such as JUDGE_API_KEY, not the key itself."
            ),
        )
    ]
    assert PASTED_KEY not in format_problems(problems)


def test_an_environment_variable_name_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, "project: p\njudge:\n  api_key_env: JUDGE_API_KEY_2\n")
    assert validate()[0] == []


def test_a_check_s_model_wins_over_the_project_s(tmp_path: Path) -> None:
    (tmp_path / "agenteval.yaml").write_text("project: p\njudge:\n  model: llama3.1:8b\n")
    settings = project_file(tmp_path).judge
    own, _ = read_judge({"criteria": "Clear", "model": "mistral:7b"})
    plain, _ = read_judge("Clear")

    assert spec.model_for(own, settings) == "mistral:7b"
    assert spec.model_for(plain, settings) == "llama3.1:8b"
    assert spec.model_for(plain, None) is None


def test_init_writes_a_judge_section_that_validates_once_uncommented(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    assert CliRunner().invoke(app, ["init"]).exit_code == 0
    settings = repo / "eval" / "agenteval.yaml"
    assert "\n# judge:" in settings.read_text()

    settings.write_text(settings.read_text().replace("\n# ", "\n"))  # uncomment it

    result = CliRunner().invoke(app, ["validate"])
    assert result.exit_code == 0, result.output
    judge = project_file(repo / "eval").judge
    assert judge is not None and judge.model and judge.api_key_env == "JUDGE_API_KEY"
    assert judge.model == "qwen3.5:4b"
    assert judge.model_dump().get("reasoning_effort") == "none"
