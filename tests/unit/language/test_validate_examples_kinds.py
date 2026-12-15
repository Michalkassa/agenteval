"""validate runs the examples of matcher, event, subject and judge words (#212, design 6.11).

A matcher word is applied to `output`, an event word passes when the event happens, and a
subject word passes when the subject exists. A judge's examples ask the judge model; with
none set they are skipped, which is a note and never a pass.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.language.schema.project import JudgeSettings
from agenteval.language.validate import validate_project

LOOSE = "{} passed, but it is listed under fail. The check may be too loose."


def answer(text: str) -> dict[str, Any]:
    return {"trace": [{"type": "message", "actor": "agent", "text": text}]}


def project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    words: str,
    traces: dict[str, Any],
    settings: str = "project: p\n",
) -> None:
    files = {"agenteval.yaml": settings, "checks/words.yaml": words}
    files |= {f"traces/{name}": json.dumps(trace) for name, trace in traces.items()}
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    monkeypatch.chdir(tmp_path)


def messages() -> list[tuple[str, str]]:
    return [(p.location.field, p.message) for p in validate_project().problems]


def test_a_matcher_word_s_examples_apply_it_to_the_output_with_its_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = (
        "define:\n  says:\n    is: matcher\n    params:\n      word: text\n"
        "    body:\n      contains: $word\n    examples:\n      with:\n        word: thanks\n"
        "      pass:\n        - traces/thanks.json\n      fail:\n        - traces/no.json\n"
    )
    traces = {"thanks.json": answer("Many thanks!"), "no.json": answer("No thanks.")}
    project(tmp_path, monkeypatch, words, traces)
    assert messages() == [("define.says.examples.fail", LOOSE.format("traces/no.json"))]


def test_an_event_word_s_examples_pass_when_the_event_happens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = (
        "define:\n  dangerous:\n    is: event\n    body:\n      tool:\n        one_of:\n"
        "          - delete_file\n    examples:\n      pass:\n        - traces/deletes.json\n"
        "      fail:\n        - traces/also-deletes.json\n"
    )
    deletes = {"trace": [{"type": "tool_call", "actor": "agent", "tool": "delete_file"}]}
    project(tmp_path, monkeypatch, words, {"deletes.json": deletes, "also-deletes.json": deletes})
    assert messages() == [
        ("define.dangerous.examples.fail", LOOSE.format("traces/also-deletes.json"))
    ]


def test_a_subject_word_s_examples_pass_when_the_subject_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = (
        "define:\n  report:\n    is: subject\n    body:\n      files: report.md\n"
        "    examples:\n      pass:\n        - traces/wrote.json\n"
        "      fail:\n        - traces/also-wrote.json\n"
    )
    wrote = {"files": {"report.md": "Churn leaks."}}
    project(tmp_path, monkeypatch, words, {"wrote.json": wrote, "also-wrote.json": wrote})
    assert messages() == [("define.report.examples.fail", LOOSE.format("traces/also-wrote.json"))]


JUDGE_WORDS = """\
define:
  explains:
    is: matcher
    body:
      judge: Explains why the column leaks
    examples:
      pass:
        - traces/good.json
  named_and_explained:
    body:
      output:
        contains: churn
        explains: true
    examples:
      fail:
        - traces/bad.json
"""
JUDGE_TRACES = {"good.json": answer("churn is known after"), "bad.json": answer("churn is odd")}
WITH_MODEL = "project: p\njudge:\n  model: llama3.1:8b\n"


class FakeModel:
    """A judge model that always says `pass`, and remembers what it was asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    def __call__(self, prompt: str, model: str, settings: JudgeSettings) -> str:
        self.asked.append((prompt, model))
        return '{"reason": "It explains it.", "verdict": "pass"}'


def test_a_judge_s_examples_ask_the_judge_model_about_the_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, JUDGE_WORDS, JUDGE_TRACES, WITH_MODEL)
    model = FakeModel()
    result = validate_project(ask=model)
    assert [(p.location.field, p.message) for p in result.problems] == [
        ("define.named_and_explained.examples.fail", LOOSE.format("traces/bad.json"))
    ]
    assert result.skipped == []
    assert {name for _, name in model.asked} == {"llama3.1:8b"}
    assert any("churn is known after" in prompt for prompt, _ in model.asked)
    assert any("churn is odd" in prompt for prompt, _ in model.asked)


def test_a_judge_s_examples_are_not_asked_again_while_nothing_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, JUDGE_WORDS, JUDGE_TRACES, WITH_MODEL)
    first, second = FakeModel(), FakeModel()
    validate_project(ask=first)
    result = validate_project(ask=second)
    assert len(first.asked) == 2
    assert second.asked == []
    assert len(result.problems) == 1


def test_without_a_judge_model_a_judge_s_examples_are_skipped_and_validate_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project(tmp_path, monkeypatch, JUDGE_WORDS, JUDGE_TRACES)
    hint = "Set one under judge → model in agenteval.yaml."
    result = CliRunner().invoke(app, ["validate"])
    assert result.exit_code == 0
    assert result.output == (
        "checks/words.yaml:7:7  define.explains.examples.pass\n"
        f"  traces/good.json was skipped: it needs a judge model, and none is set. {hint}\n"
        "checks/words.yaml:15:7  define.named_and_explained.examples.fail\n"
        f"  traces/bad.json was skipped: it needs a judge model, and none is set. {hint}\n"
        "No problems in 2 files. 2 examples were skipped.\n"
    )
