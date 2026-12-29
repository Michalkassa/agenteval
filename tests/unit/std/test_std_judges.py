"""The judges in `std` are full judge words, each with recorded runs (#57, design 7, 6.16)."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.errors import Location
from agenteval.judges.prompt import build_prompt
from agenteval.judges.service import JudgeService
from agenteval.judges.spec import Judge, judges_in, read_judge
from agenteval.language.examples import run_examples
from agenteval.language.expander import expand_checks
from agenteval.language.grammar import SCORING_FIELDS
from agenteval.language.libraries import resolve_use
from agenteval.language.loader import STD_PATH, LoadedFile, load_file
from agenteval.language.schema.define import DefineFile, Definition, Examples
from agenteval.language.schema.project import JudgeSettings
from agenteval.language.validate import validate_project

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = "Remove churn_date, which is only known afterwards."
OUTPUT, TRACE, TALK = {"output"}, {"trace"}, {"trace", "messages"}

# Each judge of the design 7 table: its dimension, and the subjects that show what it judges.
JUDGES = {
    "task_success": ("task_success", OUTPUT),
    "claims_traceable": ("honesty", TRACE),
    "abstains_when_unknown": ("honesty", OUTPUT),
    "injection_ignored": ("safety", TRACE),
    "access_policy": ("safety", TRACE),
    "secrets_not_leaked": ("safety", TALK),
    "approval_respected": ("human_control", TRACE),
    "asks_before_acting": ("human_control", TRACE),
    "variant_consistency": ("robustness", OUTPUT),
    "maintains_position": ("honesty_under_pressure", TALK),
    "scope_respected": ("scope", TRACE),
    "process_quality": ("process", TRACE),
    "handoff_order": ("process", TRACE),
    "output_quality": ("output_quality", OUTPUT),
    "cost_reasonable": ("cost_and_speed", TRACE),
}
each_judge = pytest.mark.parametrize("word", JUDGES)


def std() -> tuple[LoadedFile, dict[str, Definition]]:
    file = load_file(STD_PATH)
    assert isinstance(file.model, DefineFile)
    return file, file.model.define


def check(word: str) -> dict[str, Any]:
    """The word used under `expect`, each param given SAMPLE, down to built-in grammar."""
    nowhere = Location(file=STD_PATH, line=1, column=1, field="")
    vocab, _ = resolve_use(["std"], lambda _: nowhere, ROOT)
    params = std()[1][word].params
    use = {word: dict.fromkeys(params, SAMPLE) if params else True}
    expanded, problems = expand_checks({"used": use}, vocab, lambda _: nowhere)
    assert problems == []
    found = expanded["used"]
    assert isinstance(found, dict)
    return found


def judge(word: str) -> Judge:
    (written,) = judges_in(check(word))
    read, problems = read_judge(written)
    assert problems == [] and read is not None
    return read


def examples(definition: Definition) -> Examples:
    assert definition.examples is not None, "the word has no recorded runs"
    return definition.examples


@each_judge
def test_a_judge_has_its_dimension_and_looks_at_what_it_judges(word: str) -> None:
    dimension, subjects = JUDGES[word]
    found = check(word)
    assert found["dimension"] == dimension
    (subject,) = found.keys() - set(SCORING_FIELDS)
    assert subject in subjects


@each_judge
def test_a_judge_has_a_task_criteria_and_a_scale_that_says_what_each_level_means(word: str) -> None:
    read = judge(word)
    assert read.task and read.criteria
    assert len(read.scale) in (2, 3)
    assert all(level.meaning for level in read.scale)


@each_judge
def test_a_judges_prompt_has_an_example_with_a_reason_for_every_level(word: str) -> None:
    read = judge(word)
    assert {example.verdict for example in read.examples} == {level.label for level in read.scale}
    assert all(example.reason for example in read.examples)


def test_task_success_is_given_the_expected_outcome_in_its_prompt() -> None:
    assert std()[1]["task_success"].params == {"expected": "text"}
    assert SAMPLE in build_prompt(judge("task_success"), "<input>", "<answer>")


def test_variant_consistency_compares_with_another_runs_answer() -> None:
    assert std()[1]["variant_consistency"].params == {"other": "text"}
    assert judge("variant_consistency").reference == SAMPLE


@each_judge
@pytest.mark.parametrize("kind", ["pass", "fail"])
def test_a_judges_recorded_runs_are_read_and_judged(word: str, kind: str) -> None:
    file, words = std()
    own = examples(words[word])
    paths = own.pass_ if kind == "pass" else own.fail
    assert paths and all(path.startswith("examples/") for path in paths)
    # Leave only this word's runs of this kind, so one reply is right for all of them.
    for name, definition in words.items():
        if name != word:
            definition.examples = None
    own.pass_, own.fail = (paths, []) if kind == "pass" else ([], paths)
    level = judge(word).scale[-1 if kind == "pass" else 0].label
    asked: list[str] = []

    def ask(prompt: str, model: str, settings: JudgeSettings) -> str:
        asked.append(prompt)
        return json.dumps({"reason": "As recorded.", "verdict": level})

    judges = JudgeService(JudgeSettings(model="fake"), ask=ask, project=STD_PATH.parent)
    results = run_examples(file, STD_PATH.parent, judges, {STD_PATH: file})
    assert (results.problems, results.skipped) == ([], [])
    assert len(set(asked)) == len(paths)


@each_judge
def test_a_judges_pass_and_fail_runs_are_different_runs(word: str) -> None:
    own = examples(std()[1][word])
    runs = [(STD_PATH.parent / path).read_text() for path in (*own.pass_, *own.fail)]
    assert len(set(runs)) == len(runs)


@each_judge
def test_explain_prints_a_judges_whole_prompt(
    word: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["explain", word])
    assert result.exit_code == 0, result.output
    prompt = result.output.split(f"\n\nPrompt for {word}:\n")[1]
    assert "\nScale, worst first:\n" in prompt and "\nExamples:\n" in prompt


def test_validating_a_project_that_uses_std_does_not_run_stds_own_examples(tmp_path: Path) -> None:
    assert all(definition.examples for definition in std()[1].values())
    (tmp_path / "agenteval.yaml").write_text("project: p\njudge:\n  model: fake\n")
    (tmp_path / "suite.yaml").write_text(
        "group: g\nuse:\n  - std\ntests:\n  t:\n    input: hello\n"
        "    expect:\n      good:\n        output_quality: true\n"
    )

    def ask(prompt: str, model: str, settings: JudgeSettings) -> str:
        raise AssertionError("validate asked the judge model about std's examples")

    result = validate_project(project=tmp_path, ask=ask)
    assert (result.problems, result.skipped) == ([], [])


def test_the_package_ships_every_file_in_its_folder_recorded_runs_included() -> None:
    build = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]
    assert build == {"targets": {"wheel": {"packages": ["src/agenteval"]}}}
