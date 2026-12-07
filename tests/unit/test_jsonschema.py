"""JSON Schema for editors, generated from the models (design 13)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from typer.testing import CliRunner

from agenteval.cli import app
from agenteval.language import jsonschema
from agenteval.language.loader import parse_text, parse_yaml

ROOT = Path(__file__).resolve().parents[2]
CHECKED_IN = ROOT / "schema"
YAML_FILES = sorted(
    [*(ROOT / "examples").rglob("*.yaml"), ROOT / "tests" / "data-science-agent.yaml",
     ROOT / "src" / "agenteval" / "std" / "std.yaml"]
)  # fmt: skip


@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    schema = jsonschema.combined_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def errors(validator: Draft202012Validator, text: str) -> list[str]:
    return [e.message for e in validator.iter_errors(parse_text(text))]


def test_checked_in_schema_matches_the_models() -> None:
    stale = jsonschema.check(CHECKED_IN)
    assert not stale, f"run `agenteval schema` to update: {stale}"


@pytest.mark.parametrize("kind", ["group", "define", "agent", "user", "workflow"])
def test_kind_schemas_are_valid(kind: str) -> None:
    Draft202012Validator.check_schema(jsonschema.kind_schema(kind))


@pytest.mark.parametrize("path", YAML_FILES, ids=lambda p: p.name)
def test_project_files_match_the_schema(validator: Draft202012Validator, path: Path) -> None:
    assert list(validator.iter_errors(parse_yaml(path))) == []


@pytest.mark.parametrize(
    "text",
    [
        "group: g\ntests:\n  t:\n    inputs: hi\n",  # misspelt keyword
        "agent: a\nentry: my.Adapter\n",  # wrong form
        "user: u\ntype: robot\n",  # bad choice
        "workflow: w\nagent: a\n",  # missing run
        "suite: s\n",  # unknown kind
    ],
)
def test_mistakes_are_underlined(validator: Draft202012Validator, text: str) -> None:
    assert errors(validator, text)


def test_plain_text_input_is_accepted(validator: Draft202012Validator) -> None:
    assert errors(validator, "group: g\ntests:\n  t:\n    input: hello\n") == []


def test_test_and_group_are_told_apart(validator: Draft202012Validator) -> None:
    # A test with group-like keys and a group with test-like keys both validate.
    text = """\
group: g
tests:
  t:
    input: hi
    expect:
      c:
        output:
          contains: x
  inner:
    input: hi
    tests:
      t2:
        held_out: true
"""
    assert errors(validator, text) == []
    # `held_out` belongs to tests only.
    assert errors(validator, "group: g\ntests:\n  inner:\n    held_out: true\n    tests: {}\n")


def test_keywords_have_descriptions() -> None:
    defs: dict[str, Any] = jsonschema.combined_schema()["$defs"]
    for name in ("GroupSpec", "TestSpec", "AgentFile", "WorkflowFile", "NamedCheck"):
        for field, prop in defs[name]["properties"].items():
            assert prop.get("description"), f"{name}.{field} has no description"


def test_cli_writes_and_checks(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "schema"
    assert runner.invoke(app, ["schema", "--check", "--out", str(out)]).exit_code == 1
    assert runner.invoke(app, ["schema", "--out", str(out)]).exit_code == 0
    assert {p.name for p in out.iterdir()} == set(jsonschema.render())
    assert runner.invoke(app, ["schema", "--check", "--out", str(out)]).exit_code == 0
    (out / "group.schema.json").write_text("{}")
    result = runner.invoke(app, ["schema", "--check", "--out", str(out)])
    assert result.exit_code == 1 and "group.schema.json" in result.output
