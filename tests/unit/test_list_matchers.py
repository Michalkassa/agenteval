"""Membership, list, each-item and structure matchers (design 6.8)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agenteval.evaluation.matchers import match_all

TOOLS = [
    {"name": "read_file", "result": "success"},
    {"name": "run_python", "result": "failure"},
    {"name": "run_python", "result": "success"},
]
ANSWER = {"auc": 0.81, "method": "holm", "features": ["tenure", "plan"]}


def outcome(actual: Any, spec: Any) -> tuple[bool | None, str]:
    result = match_all(actual, spec)
    return result.passed, result.explanation


# Each operator passes and fails.


@pytest.mark.parametrize(
    ("actual", "passing", "failing", "failure"),
    [
        (
            "holm",
            {"one_of": ["bonferroni", "holm"]},
            {"one_of": ["bh"]},
            "'holm' is not one of 'bh'",
        ),
        (
            "Holm",
            {"one_of": ["holm"], "case_sensitive": False},
            {"one_of": ["holm"]},
            "is not one of",
        ),
        (3, {"one_of": [1, 2, 3.0]}, {"one_of": [1, 2]}, "3 is not one of 1, 2"),
        ("holm", {"in": ["holm", "bh"]}, {"in": ["bh"]}, "'holm' is not one of 'bh'"),
        ("leak", {"in": "data leakage"}, {"in": "overfitting"}, "'leak' is not in 'overfitting'"),
        (
            ["tenure"],
            {"subset_of": ["tenure", "plan"]},
            {"subset_of": ["plan"]},
            "'tenure' not allowed",
        ),
        (
            ["tenure", "plan"],
            {"superset_of": ["plan"]},
            {"superset_of": ["plan", "churn_date"]},
            "missing 'churn_date'",
        ),
        (
            TOOLS,
            {"has": {"name": "run_python", "result": "failure"}},
            {"has": {"name": "delete_file"}},
            "no item has name: 'delete_file'",
        ),
        (
            TOOLS,
            {"has": {"name": {"starts_with": "run"}}},
            {"has": {"name": {"ends_with": "x"}}},
            "no item has",
        ),
        (
            [1, 2, 2, 5],
            {"sorted": True},
            {"sorted": "descending"},
            "is not sorted descending: 1 comes before 2",
        ),
        (
            ["c", "b", "a"],
            {"sorted": "descending"},
            {"sorted": True},
            "is not sorted ascending: 'c' comes before 'b'",
        ),
        (
            [3, 1],
            {"sorted": False},
            {"sorted": "ascending"},
            "is not sorted ascending: 3 comes before 1",
        ),
        (["a", "b"], {"unique": True}, {"unique": False}, "has no repeats"),
        (
            ["a", "A"],
            {"unique": True},
            {"unique": True, "case_sensitive": False},
            "'A' appears more than once",
        ),
        (
            [0.7, 0.9],
            {"each": {"between": {"min": 0.5, "max": 1}}},
            {"each": {"at_least": 0.8}},
            "item 1: 0.7 is not at least 0.8",
        ),
        (
            TOOLS,
            {"some": {"result": {"equals": "failure"}}},
            {"some": {"result": {"equals": "timeout"}}},
            "none of 3 items pass",
        ),
        (
            TOOLS,
            {"no": {"name": {"equals": "delete_file"}}},
            {"no": {"name": {"equals": "read_file"}}},
            "item 1 passes, but should not",
        ),
        (ANSWER, {"keys": ["auc", "method"]}, {"keys": ["auc", "pvalue"]}, "has no key 'pvalue'"),
        (
            ANSWER,
            {"keys": {"count": 3}},
            {"keys": {"contains": "pvalue"}},
            "keys: 'pvalue' is not among 3 items",
        ),
    ],
    ids=lambda v: next(iter(v)) if isinstance(v, dict) else None,
)
def test_each_operator_passes_and_fails(
    actual: Any, passing: Any, failing: Any, failure: str
) -> None:
    assert outcome(actual, passing)[0] is True, outcome(actual, passing)[1]
    passed, explanation = outcome(actual, failing)
    assert passed is False, explanation
    assert failure in explanation


def test_each_on_an_empty_list_passes_and_some_fails() -> None:
    assert outcome([], {"each": {"equals": 1}}) == (True, "all 0 items pass")
    assert outcome([], {"some": {"equals": 1}}) == (False, "none of 0 items pass")
    assert outcome([], {"no": {"equals": 1}})[0] is True


def test_each_goes_over_a_maps_values_such_as_globbed_files() -> None:
    files = {"a.md": "# Report", "b.md": "no heading"}
    assert outcome(files, {"each": {"starts_with": "#"}}) == (
        False,
        "b.md: 'no heading' does not start with '#'",
    )


def test_each_with_a_plain_value_means_equals() -> None:
    assert outcome(["x", "x"], {"each": "x"})[0] is True


def test_nested_field_matching_goes_into_maps_inside_lists() -> None:
    run = {"model": {"features": ["tenure", "plan"], "metrics": {"auc": 0.81}}}
    spec = {
        "model": {
            "features": {"subset_of": ["tenure", "plan", "region"], "unique": True},
            "metrics": {"auc": {"at_least": 0.8}},
        }
    }
    assert outcome(run, spec)[0] is True


SCHEMA = {
    "type": "object",
    "required": ["auc", "method"],
    "properties": {"auc": {"type": "number", "maximum": 1}, "method": {"enum": ["holm", "bh"]}},
}


def test_schema_written_in_place() -> None:
    assert outcome(ANSWER, {"schema": SCHEMA}) == (True, "follows the schema")
    assert outcome({"auc": 1.4}, {"schema": SCHEMA}) == (
        False,
        "does not follow the schema: the value: 'method' is a required property (and 1 more problem)",
    )


def test_schema_from_a_file_in_the_project_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "answer.json").write_text(json.dumps(SCHEMA))
    monkeypatch.chdir(tmp_path)
    assert outcome(ANSWER, {"schema": "schemas/answer.json"})[0] is True
    assert outcome({"auc": 0.8, "method": "x"}, {"schema": "schemas/answer.json"}) == (
        False,
        "does not follow the schema: method: 'x' is not one of ['holm', 'bh']",
    )


def test_schema_after_json_checks_a_structured_answer() -> None:
    assert outcome('{"auc": 0.81, "method": "holm"}', {"json": {"schema": SCHEMA}})[0] is True


@pytest.mark.parametrize(
    ("actual", "spec", "message"),
    [
        ("x", {"one_of": "holm"}, "'one_of' needs a list of options"),
        ("x", {"in": None}, "'in' needs a list or text, not None"),
        (["x"], {"in": "text"}, "'in' on text needs text, but the value is a list"),
        ("x", {"in": {"a": 1}}, "'in' needs a list or text"),
        ("x", {"subset_of": ["x"]}, "'subset_of' needs a list, but the value is text"),
        (["x"], {"superset_of": "x"}, "'superset_of' needs a list of values"),
        (TOOLS, {"has": "run_python"}, "'has' needs the fields an item must have"),
        ([1, "a"], {"sorted": True}, "'sorted' needs a list of all numbers or all text"),
        ([1], {"sorted": "up"}, "'sorted' takes true, false, ascending or descending"),
        ([1], {"unique": "yes"}, "'unique' takes true or false"),
        ("text", {"each": {"equals": 1}}, "'each' needs a list or a map, but the value is text"),
        (["a", ["b"]], {"each": {"starts_with": "a"}}, "item 2: 'starts_with' needs text"),
        (["a"], {"keys": ["a"]}, "'keys' needs a map, but the value is a list"),
        (ANSWER, {"schema": "missing.json"}, "the schema file 'missing.json' does not exist"),
        (ANSWER, {"schema": {"type": "thing"}}, "the schema is not valid JSON Schema"),
        (ANSWER, {"schema": 3}, "'schema' needs a JSON Schema file or a schema"),
    ],
)
def test_mistakes_are_errors(actual: Any, spec: Any, message: str) -> None:
    passed, explanation = outcome(actual, spec)
    assert passed is None, explanation
    assert explanation.startswith(message), explanation
