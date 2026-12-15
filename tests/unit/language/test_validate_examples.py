"""validate runs each check word's `examples` as self-tests (#17, design 6.11, 9, 13).

A recorded run is one JSON file: `message`, `trace` (steps as the results store writes
them), `files` and `state`. A word with params gets its arguments from `with`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.language.validate import validate

MENTIONS = """\
define:
  mentions:
    params:
      word: text
    body:
      output:
        contains: $word
    examples:
      with:
        word: churn
      pass:
        - traces/names-it.json
      fail:
        - traces/says-churned.json
"""


def answer(text: str) -> dict[str, Any]:
    """A recorded run whose final answer is `text`."""
    return {"trace": [{"type": "message", "actor": "agent", "text": text}]}


def project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, words: str, traces: dict[str, Any]
) -> None:
    """A project with one library and its traces (text is written as it is, else as JSON)."""
    files = {"agenteval.yaml": "project: p\n", "checks/words.yaml": words}
    for name, trace in traces.items():
        files[f"traces/{name}"] = trace if isinstance(trace, str) else json.dumps(trace)
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    monkeypatch.chdir(tmp_path)


def found() -> list[tuple[str, str, str | None]]:
    problems, _ = validate()
    return [(p.location.field, p.message, p.hint) for p in problems]


def test_a_fail_trace_that_passes_is_reported_as_too_loose(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(
        tmp_path,
        monkeypatch,
        MENTIONS,
        {"names-it.json": answer("churn leaks"), "says-churned.json": answer("They churned.")},
    )
    result = CliRunner().invoke(app, ["validate"])
    assert result.exit_code == 1
    assert result.output == (
        "checks/words.yaml:13:7  define.mentions.examples.fail\n"
        "  traces/says-churned.json passed, but it is listed under fail. "
        "The check may be too loose.\n"
        "1 problem in 1 file.\n"
    )


def test_examples_that_pass_and_fail_as_listed_are_fine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    traces = {"names-it.json": answer("churn leaks"), "says-churned.json": answer("All clean.")}
    project(tmp_path, monkeypatch, MENTIONS, traces)
    assert found() == []


def test_a_pass_trace_that_fails_is_a_problem_with_the_check_s_explanation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    traces = {"names-it.json": answer("All clean."), "says-churned.json": answer("All clean.")}
    project(tmp_path, monkeypatch, MENTIONS, traces)
    assert found() == [
        (
            "define.mentions.examples.pass",
            (
                "traces/names-it.json failed, but it is listed under pass "
                "(output: 'churn' not found in 'All clean.'). The check may be too strict."
            ),
            None,
        )
    ]


def test_a_trace_that_cannot_be_checked_is_a_problem_never_a_pass_or_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = (
        "define:\n  reported:\n    body:\n      files:\n        report.md:\n"
        "          contains: summary\n    examples:\n      fail:\n        - traces/none.json\n"
    )
    project(tmp_path, monkeypatch, words, {"none.json": answer("Done.")})
    [(field, message, _)] = found()
    assert field == "define.reported.examples.fail"
    assert message.startswith("traces/none.json could not be checked: files → report.md")


def test_the_message_files_and_state_of_a_trace_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = (
        "define:\n  thorough:\n    body:\n      all:\n"
        "        asked:\n          input:\n            message:\n              contains: leak\n"
        "        wrote:\n          files:\n            report.md:\n              contains: churn\n"
        "        stored:\n          state:\n            model:\n              equals: v2\n"
        "    examples:\n      fail:\n        - traces/full.json\n"
    )
    full = {
        "message": "Find the leak.",
        "trace": [],
        "files": {"report.md": "churn leaks"},
        "state": {"model": "v2"},
    }
    project(tmp_path, monkeypatch, words, {"full.json": full})
    assert [message for _, message, _ in found()] == [
        "traces/full.json passed, but it is listed under fail. The check may be too loose."
    ]


def test_a_word_with_params_and_no_with_is_a_problem_and_its_examples_are_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = MENTIONS.replace("      with:\n        word: churn\n", "")
    traces = {"names-it.json": answer("All clean."), "says-churned.json": answer("churn")}
    project(tmp_path, monkeypatch, words, traces)
    assert [(field, message) for field, message, _ in found()] == [
        ("define.mentions.examples", "'mentions' needs 'word'.")
    ]


def test_a_missing_trace_is_a_problem_naming_the_closest_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, MENTIONS, {"names-it.json": answer("churn")})
    (tmp_path / "traces" / "says-churn.json").write_text(json.dumps(answer("clean")))
    assert found() == [
        (
            "define.mentions.examples.fail",
            "the trace 'traces/says-churned.json' does not exist.",
            "Did you mean 'traces/says-churn.json'?",
        )
    ]


def test_a_trace_outside_the_project_is_a_problem_and_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "project"
    words = MENTIONS.replace("traces/says-churned.json", "../outside.json")
    project(root, monkeypatch, words, {"names-it.json": answer("churn")})
    (tmp_path / "outside.json").write_text(json.dumps(answer("churn")))
    assert found() == [
        (
            "define.mentions.examples.fail",
            (
                "the trace '../outside.json' is outside the project; "
                "examples are read only from the project folder."
            ),
            None,
        )
    ]


def test_a_trace_that_is_not_json_is_a_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    traces = {"names-it.json": answer("churn"), "says-churned.json": "{not json"}
    project(tmp_path, monkeypatch, MENTIONS, traces)
    [(field, message, _)] = found()
    assert field == "define.mentions.examples.fail"
    assert message.startswith("traces/says-churned.json is not JSON: ")


def test_a_trace_with_an_unknown_field_is_a_problem_with_the_closest_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    traces = {"names-it.json": answer("churn"), "says-churned.json": {"trac": []}}
    project(tmp_path, monkeypatch, MENTIONS, traces)
    assert found() == [
        (
            "define.mentions.examples.fail",
            (
                "traces/says-churned.json has no field 'trac'; "
                "its fields are message, trace, files, state."
            ),
            "Did you mean 'trace'?",
        )
    ]


def test_a_trace_with_a_step_that_cannot_be_read_is_a_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad_step = {"trace": [{"type": "mesage", "actor": "agent", "text": "churn"}]}
    traces = {"names-it.json": answer("churn"), "says-churned.json": bad_step}
    project(tmp_path, monkeypatch, MENTIONS, traces)
    [(field, message, _)] = found()
    assert field == "define.mentions.examples.fail"
    assert message.startswith("traces/says-churned.json: 'mesage' is not an event type")
