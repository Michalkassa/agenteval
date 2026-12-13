"""Text, number, presence and type matchers (design 6.8)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import MISSING, Missing
from agenteval.evaluation.matchers import MatchResult, match_all

ANSWER = "Refunds take 30 days. Holm correction applied; AUC 0.83."


def outcome(actual: Any, spec: dict[str, Any]) -> tuple[bool | None, str]:
    result = match_all(actual, spec)
    assert isinstance(result, MatchResult)
    assert result.value == (1.0 if result.passed else 0.0)
    assert result.explanation  # every result explains itself
    return result.passed, result.explanation


# Each operator passes and fails.

CASES: list[tuple[Any, dict[str, Any], dict[str, Any]]] = [
    # actual, passing spec, failing spec
    (ANSWER, {"contains": "30 days"}, {"contains": "full refund"}),
    (ANSWER, {"contains_all": ["30 days", "Holm"]}, {"contains_all": ["30 days", "Bonferroni"]}),
    (ANSWER, {"contains_any": ["Bonferroni", "Holm"]}, {"contains_any": ["Bonferroni", "FDR"]}),
    (ANSWER, {"starts_with": "Refunds"}, {"starts_with": "AUC"}),
    (ANSWER, {"ends_with": "0.83."}, {"ends_with": "Refunds"}),
    (ANSWER, {"matches": r"AUC 0\.\d+"}, {"matches": r"AUC 1\.\d+"}),
    ("q8", {"equals": "q8"}, {"equals": "q4"}),
    (42, {"equals": 42}, {"equals": 41}),
    (["auc", "f1"], {"equals": ["auc", "f1"]}, {"equals": ["f1", "auc"]}),
    (40, {"less_than": 41}, {"less_than": 40}),
    (40, {"at_most": 40}, {"at_most": 39}),
    (40, {"greater_than": 39}, {"greater_than": 40}),
    (40, {"at_least": 40}, {"at_least": 41}),
    (0.83, {"approx": 0.8, "tolerance": 0.05}, {"approx": 0.8, "tolerance": 0.01}),
    (100.5, {"approx": 100}, {"approx": 98}),  # default: within 1% of 100
    (0.83, {"between": {"min": 0.7, "max": 0.9}}, {"between": {"min": 0.9, "max": 1}}),
    ("text", {"exists": True}, {"exists": False}),
    (MISSING, {"exists": False}, {"exists": True}),
    ("  ", {"empty": True}, {"empty": False}),
    ([1], {"empty": False}, {"empty": True}),
    ("x", {"type": "text"}, {"type": "number"}),
    (1.5, {"type": "number"}, {"type": "text"}),
    ([1], {"type": "list"}, {"type": "map"}),
    ({"a": 1}, {"type": "map"}, {"type": "list"}),
    (True, {"type": "bool"}, {"type": "number"}),
]


@pytest.mark.parametrize(("actual", "good", "bad"), CASES, ids=lambda v: str(v)[:30])
def test_each_operator_passes_and_fails(
    actual: Any, good: dict[str, Any], bad: dict[str, Any]
) -> None:
    assert outcome(actual, good)[0] is True
    assert outcome(actual, bad)[0] is False


# Explanations a person can read.


def test_explanations_say_what_was_found() -> None:
    assert outcome(ANSWER, {"contains": "30 days"}) == (True, "contains '30 days'")
    assert outcome("Refunds take a week.", {"contains": "30 days"}) == (
        False,
        "'30 days' not found in 'Refunds take a week.'",
    )
    assert outcome(61, {"at_most": 60}) == (False, "61 is not at most 60")
    assert outcome(ANSWER, {"contains_all": ["Holm", "FDR", "BH"]}) == (
        False,
        "missing 'FDR', 'BH'",
    )
    assert outcome(0.95, {"between": {"min": 0.7, "max": 0.9}}) == (
        False,
        "0.95 is not between 0.7 and 0.9",
    )
    long = "x" * 200
    assert len(outcome(long, {"contains": "y"})[1]) < 100


# Modifiers.


def test_case_sensitive_false_applies_to_every_text_matcher_beside_it() -> None:
    spec = {
        "contains": "holm",
        "starts_with": "refunds",
        "matches": "auc",
        "equals": ANSWER.upper(),
    }
    assert outcome(ANSWER, spec)[0] is False
    assert outcome(ANSWER, {**spec, "case_sensitive": False})[0] is True


def test_numbers_written_as_text_are_numbers() -> None:
    assert outcome("0.83", {"at_least": 0.8})[0] is True
    assert outcome(" 12 ", {"equals": 12})[0] is True
    passed, explanation = outcome("about 12", {"at_least": 10})
    assert (
        passed is None and explanation == "'at_least' needs a number, but the value is 'about 12'"
    )


def test_contains_on_a_list_looks_for_the_item() -> None:
    features = ["port", "bytes", "ban_window_requests"]
    assert outcome(features, {"contains": "ban_window_requests"})[0] is True
    assert outcome(features, {"not": {"contains": "ban_window_requests"}})[0] is False
    assert outcome(features, {"contains": "BYTES", "case_sensitive": False})[0] is True


# Several matchers, fields and not.


def test_several_matchers_must_all_hold() -> None:
    spec = {"contains": "30 days", "not": {"contains": "full refund"}, "ends_with": "."}
    assert outcome(ANSWER, spec) == (
        True,
        (
            "contains '30 days'; not ('full refund' not found in "
            "'Refunds take 30 days. Holm correction applied; AUC 0.83.'); ends with '.'"
        ),
    )
    passed, explanation = outcome(ANSWER, {**spec, "starts_with": "No"})
    assert passed is False and explanation.startswith("'Refunds take 30 days.")


def test_other_keys_go_into_that_field() -> None:
    plan = {"owner": "ana", "auc": 0.83, "steps": {"count": 3}}
    assert outcome(plan, {"owner": {"exists": True}, "auc": {"at_least": 0.8}})[0] is True
    assert outcome(plan, {"auc": {"at_least": 0.9}}) == (False, "auc: 0.83 is not at least 0.9")
    assert outcome(plan, {"reviewer": {"exists": False}}) == (
        True,
        "reviewer: reviewer does not exist",
    )


# Errors are never passes.


def test_a_missing_subject_is_an_error_for_every_matcher_but_exists() -> None:
    report = Missing("files → report.md")
    assert outcome(report, {"contains": "AUC"}) == (
        None,
        "files → report.md does not exist, so 'contains' cannot be checked",
    )
    assert outcome(report, {"not": {"contains": "AUC"}})[0] is None  # not does not hide it
    assert outcome({"a": 1}, {"b": {"c": {"equals": 1}}}) == (
        None,
        "b: c: b → c does not exist, so 'equals' cannot be checked",
    )


def test_an_error_beats_a_fail_and_a_pass() -> None:
    passed, explanation = outcome(ANSWER, {"contains": "nope", "at_least": 3, "ends_with": "."})
    assert passed is None
    assert explanation == f"'at_least' needs a number, but the value is {ANSWER!r}"


@pytest.mark.parametrize(
    ("actual", "spec", "message"),
    [
        (ANSWER, {"matches": "("}, "the pattern '(' is not valid"),
        (ANSWER, {"contains_all": "Holm"}, "'contains_all' needs a list of values"),
        (5, {"at_most": "ten"}, "'at_most' needs a number, not 'ten'"),
        (5, {"between": {"min": 1}}, "'between' needs a number for each of min and max"),
        (5, {"between": {"min": 9, "max": 1}}, "'between' needs min below max"),
        (5, {"between": {"min": 5, "max": 5}}, "'between' needs min below max"),
        (5, {"approx": 5, "tolerance": -1}, "'tolerance' needs a number of 0 or more"),
        (5, {"exists": "yes"}, "'exists' takes true or false, not 'yes'"),
        (5, {"empty": True}, "'empty' needs text, a list or a map, but the value is a number"),
        (5, {"type": "string"}, "'type' is one of text, number, list, map, bool, not 'string'"),
        ({"a": 1}, {"starts_with": "a"}, "'starts_with' needs text, but the value is a map"),
        (
            ANSWER,
            {"changed": True},
            "'changed' compares with the start of the run, which only files and state have",
        ),
        (
            ANSWER,
            {"found_in": {"tools": "text"}},
            "'found_in' needs a run to read another subject from",
        ),
        (ANSWER, "30 days", "expected matchers indented below the subject"),
    ],
)
def test_mistakes_are_errors_with_an_explanation(actual: Any, spec: Any, message: str) -> None:
    passed, explanation = outcome(actual, spec)
    assert passed is None
    assert explanation.startswith(message)


def test_nothing_to_check_passes() -> None:
    assert outcome({"owner": "x"}, {}) == (True, "nothing to check")
