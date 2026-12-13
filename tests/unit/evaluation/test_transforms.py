"""Transforms reshape a subject before matching (design 6.7)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Missing
from agenteval.evaluation.matchers import match_all
from agenteval.evaluation.transforms import TRANSFORMS, TransformError, apply
from agenteval.language.grammar import TRANSFORMS as GRAMMAR_TRANSFORMS

ANSWER = """\
The model reaches AUC 0.81 on 1,200 rows (v2 pipeline), up from -0.5 drift.

```python
model.fit(X, y)
```

```json
{"auc": 0.81, "method": "holm"}
```
"""


def outcome(actual: Any, spec: Any) -> tuple[bool | None, str]:
    result = match_all(actual, spec)
    return result.passed, result.explanation


def test_every_transform_in_the_grammar_is_here() -> None:
    assert set(TRANSFORMS) | {"where"} == set(GRAMMAR_TRANSFORMS)


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("json", '{"auc": 0.81, "features": ["tenure"]}', {"auc": 0.81, "features": ["tenure"]}),
        ("json", '```json\n{"auc": 0.81}\n```', {"auc": 0.81}),
        ("yaml", "auc: 0.81\nmethod: holm\n", {"auc": 0.81, "method": "holm"}),
        (
            "csv",
            "column,leaks\nchurn_date,yes\ntenure,no\n",
            [
                {"column": "churn_date", "leaks": "yes"},
                {"column": "tenure", "leaks": "no"},
            ],
        ),
        ("lines", "first\n\n  \nsecond\r\nthird", ["first", "second", "third"]),
        ("words", "Don't leak: train-test split!", ["Don't", "leak", "train-test", "split"]),
        ("numbers", ANSWER, [0.81, 1200, -0.5, 0.81]),
        ("numbers", "between .5 and 1e3, or 7.", [0.5, 1000.0, 7]),
        ("code", ANSWER, ["model.fit(X, y)", '{"auc": 0.81, "method": "holm"}']),
        ("count", ["a", "b"], 2),
        ("count", {"a": 1}, 1),
        ("length", "four", 4),
        ("length", [1, 2, 3], 3),
        ("first", ["a", "b"], "a"),
        ("last", ["a", "b"], "b"),
        ("text", "as is", "as is"),
        ("text", 0.81, "0.81"),
        ("text", ["one", "two"], "one\ntwo"),
        ("text", {"auc": 0.81}, '{"auc": 0.81}'),
        ("text", None, ""),
        ("text", b"bytes", "bytes"),
    ],
)
def test_each_transform_reshapes_its_value(name: str, value: Any, expected: Any) -> None:
    assert apply(name, value) == expected


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("json", "auc is 0.81", "it is not valid JSON: Expecting value at line 1 column 1"),
        ("yaml", "auc: [0.81", "it is not valid YAML:"),
        ("csv", "a,b\n1,2,3\n", "it is not a table: row 2 has 3 cells, the header has 2"),
        ("csv", "", "it has no header row"),
        ("lines", 12, "'lines' needs text, but the value is a number"),
        ("json", b"\x80\x04", "'json' needs text, but the value is binary"),
        ("count", "text", "'count' needs a list or a map, but the value is text"),
        ("length", 3, "'length' needs text, a list or a map, but the value is a number"),
        ("first", [], "the list is empty, so it has no first item"),
        ("last", "abc", "'last' needs a list, but the value is text"),
    ],
)
def test_a_value_that_cannot_be_reshaped_raises(name: str, value: Any, message: str) -> None:
    with pytest.raises(TransformError) as raised:
        apply(name, value)
    assert str(raised.value).startswith(message)


def test_a_missing_value_stays_missing_one_level_deeper() -> None:
    assert apply("json", Missing("files → report.json")) == Missing("files → report.json → json")


def test_going_into_parsed_structure() -> None:
    spec = {"json": {"auc": {"between": {"min": 0.7, "max": 0.9}}, "method": {"equals": "holm"}}}
    passed, explanation = outcome('{"auc": 0.83, "method": "holm"}', spec)
    assert passed is True
    assert explanation == "json: auc: 0.83 is between 0.7 and 0.9; method: equals 'holm'"


def test_a_parse_failure_is_an_error_not_a_fail() -> None:
    assert outcome("I think AUC is about 0.8", {"json": {"auc": {"at_least": 0.7}}}) == (
        None,
        "json: it is not valid JSON: Expecting value at line 1 column 1",
    )


def test_a_parse_failure_inside_not_stays_an_error() -> None:
    assert outcome("no json", {"not": {"json": {"auc": {"exists": True}}}})[0] is None


def test_count_and_length_take_a_number_or_matchers() -> None:
    assert outcome(["a", "b"], {"count": 2}) == (True, "count: equals 2")
    assert outcome(["a", "b"], {"count": {"at_most": 1}}) == (False, "count: 2 is not at most 1")
    assert outcome("hello", {"length": {"between": {"min": 1, "max": 10}}})[0] is True


def test_transforms_chain() -> None:
    passed, explanation = outcome(
        ANSWER, {"code": {"last": {"json": {"method": {"equals": "holm"}}}}}
    )
    assert passed is True, explanation
    assert outcome(ANSWER, {"numbers": {"first": {"approx": 0.81}}})[0] is True
    assert outcome(ANSWER, {"lines": {"count": {"at_least": 5}}})[0] is True


TOOLS = [
    {"name": "read_file", "args": {"path": "a.csv"}, "result": "success"},
    {"name": "run_python", "args": {"code": "fit()"}, "result": "failure"},
    {"name": "run_python", "args": {"code": "fit(drop)"}, "result": "success"},
]


def test_where_keeps_the_items_that_pass_then_checks_the_rest() -> None:
    spec = {"where": {"name": {"equals": "run_python"}}, "count": {"at_most": 10}}
    assert outcome(TOOLS, spec) == (True, "where (2 of 3): count: 2 is at most 10")


def test_where_with_a_failing_check_after_it() -> None:
    spec = {"where": {"result": {"equals": "failure"}}, "count": 0}
    assert outcome(TOOLS, spec) == (False, "where (1 of 3): count: is 1, not 0")


def test_where_then_each_kept_item() -> None:
    spec = {
        "where": {"name": {"equals": "run_python"}},
        "first": {"args": {"code": {"equals": "fit()"}}},
    }
    assert outcome(TOOLS, spec)[0] is True


def test_where_on_an_item_it_cannot_decide_is_an_error() -> None:
    spec = {"where": {"nmae": {"equals": "run_python"}}, "count": 0}
    passed, explanation = outcome(TOOLS, spec)
    assert passed is None
    assert explanation.startswith("where: item 1: nmae: nmae does not exist")


def test_where_needs_a_list() -> None:
    assert outcome("text", {"where": {"equals": "x"}, "count": 1}) == (
        None,
        "'where' needs a list, but the value is 'text'",
    )


def test_where_on_a_missing_value_is_an_error() -> None:
    passed, explanation = outcome(
        Missing("tools"), {"where": {"name": {"equals": "x"}}, "count": 1}
    )
    assert passed is None
    assert explanation == "count: tools → count does not exist, so 'equals' cannot be checked"


def test_a_maps_own_field_wins_over_a_transform_of_the_same_name() -> None:
    assert outcome({"code": "fit()", "text": "hi"}, {"code": {"equals": "fit()"}})[0] is True
    assert outcome({"count": 5}, {"count": {"at_least": 3}}) == (True, "count: 5 is at least 3")
    assert outcome({"a": 1, "b": 2}, {"count": 2}) == (True, "count: equals 2")


def test_a_field_named_like_a_matcher_is_the_field_when_checks_are_under_it() -> None:
    event = {"type": "handoff", "to": "reviewer"}
    assert outcome(event, {"type": {"equals": "handoff"}}) == (True, "type: equals 'handoff'")
    assert outcome(event, {"type": "map"})[0] is True  # the matcher: the event is a map
