"""`agenteval explain` (design 12)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.language.expander import built_in, explain
from agenteval.language.validate import project_words

EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "meta-statistician"

KINDS = """\
define:
  dangerous:
    is: event
    body:
      tool:
        one_of:
          - delete_file
          - drop_table
  valid_step:
    is: matcher
    body:
      owner:
        exists: true
      substeps:
        each:
          valid_step: true
  short:
    is: matcher
    params:
      limit: number
    body:
      length:
        at_most: $limit
  plan_of:
    is: subject
    params:
      part: text
    body:
      output:
        json: $part
  report:
    is: subject
    body:
      files: report.md
  capped:
    params:
      limit: number
    body:
      output:
        short:
          limit: $limit
"""


@pytest.fixture
def example(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "project"
    shutil.copytree(EXAMPLE, root)
    (root / "checks" / "kinds.yaml").write_text(KINDS)
    monkeypatch.chdir(root)
    return root


def explained(word: str) -> object:
    vocab, _ = project_words()
    expansion, problems = explain(word, vocab)
    assert problems == []
    return expansion


def test_flags_leak_expands_to_built_in_grammar_with_its_param(example: Path) -> None:
    assert explained("flags_leak") == {
        "all": {
            "named": {"output": {"contains": "$column", "case_sensitive": False}},
            "removed": {"state": {"model": {"features": {"not": {"contains": "$column"}}}}},
            "explained": {"output": {"judge": "Explains why $column gives away the answer"}},
        }
    }


def test_every_kind_of_word_is_explained_where_it_belongs(example: Path) -> None:
    assert explained("dangerous") == {"tool": {"one_of": ["delete_file", "drop_table"]}}
    assert explained("short") == {"length": {"at_most": "$limit"}}
    assert explained("plan_of") == {"output": {"json": {"$part": "..."}}}
    assert explained("report") == {"files": {"report.md": "..."}}
    # a number param stands in as `$limit` for the words inside, too
    assert explained("capped") == {"output": {"length": {"at_most": "$limit"}}}
    step = explained("valid_step")
    assert isinstance(step, dict) and step["owner"] == {"exists": True}


def test_std_words_are_known(example: Path) -> None:
    expansion = explained("task_success")
    assert isinstance(expansion, dict)
    assert expansion["dimension"] == "task_success"
    assert "$expected" in str(expansion["output"]["judge"])


def test_built_in_keywords_say_what_they_are() -> None:
    assert (
        built_in("contains")
        == "'contains' is built into the language: a text matcher (design 6.8)."
    )
    assert built_in("at_least") == (
        "'at_least' is built into the language: a combinator: combines named checks "
        "(design 6.9); also a numbers matcher (design 6.8)."
    )
    assert built_in("flags_leak") is None


def test_cli_prints_a_word_with_its_description(example: Path) -> None:
    result = CliRunner().invoke(app, ["explain", "flags_leak"])
    assert result.exit_code == 0
    assert result.output.startswith(
        "flags_leak  (checks/statistics.yaml, check)\n"
        "  Names the leaky column, explains it, and removes it.\n"
        "  params: column (text)\n\n"
        "flags_leak:\n  all:\n    named:\n      output:\n        contains: $column\n"
    )


def test_cli_prints_a_whole_test(example: Path) -> None:
    result = CliRunner().invoke(app, ["explain", "meta-statistician-basic/leakage/spots-leak"])
    assert result.exit_code == 0
    assert "contains: ban_window_requests" in result.output
    assert "asked_before_changing" not in result.output  # expanded away
    assert "never:\n          tool: update_model" in result.output


def test_cli_suggests_the_closest_word_or_test(example: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["explain", "flag_leak"])
    assert result.exit_code == 1
    assert result.output == (
        "'flag_leak' is not a known word. Did you mean 'flags_leak' (checks/statistics.yaml)?\n"
    )
    result = runner.invoke(app, ["explain", "meta-statistician-basic/leakage/spots-lek"])
    assert result.exit_code == 1
    assert "Did you mean 'meta-statistician-basic/leakage/spots-leak'?" in result.output


def test_cli_explains_built_in_keywords(example: Path) -> None:
    result = CliRunner().invoke(app, ["explain", "never"])
    assert result.exit_code == 0
    assert result.output == "'never' is built into the language: an event check (design 6.10).\n"
