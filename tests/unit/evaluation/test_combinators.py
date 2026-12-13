"""Combinators join named checks without turning an error into a pass (design 6.9)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Step, Test
from agenteval.evaluation.combinators import check, evaluate
from agenteval.evaluation.matchers import MatchResult, error, failed, passed

# A stand-in leaf: {"is": "pass" | "fail" | "error"} decides as written.
P, F, E = {"is": "pass"}, {"is": "fail"}, {"is": "error"}


def leaf(spec: dict[str, Any]) -> MatchResult:
    return {"pass": passed("yes"), "fail": failed("no"), "error": error("cannot tell")}[spec["is"]]


def decide(spec: Any) -> bool | None:
    return evaluate(spec, leaf).passed


def named(*outcomes: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f"c{n}": o for n, o in enumerate(outcomes, start=1)}


@pytest.mark.parametrize(
    ("kind", "children", "expected"),
    [
        ("all", (P, P), True),
        ("all", (P, F), False),
        ("all", (F, E), False),  # decided by the fail
        ("all", (P, E), None),
        ("any", (F, P), True),
        ("any", (E, P), True),  # decided by the pass
        ("any", (F, F), False),
        ("any", (F, E), None),  # an error is not silently a fail, nor a pass
        ("none", (F, F), True),
        ("none", (F, P), False),
        ("none", (E, P), False),
        ("none", (F, E), None),
    ],
)
def test_all_any_none_with_three_outcomes(
    kind: str, children: tuple, expected: bool | None
) -> None:
    assert decide({kind: named(*children)}) is expected


@pytest.mark.parametrize(("inner", "expected"), [(P, False), (F, True), (E, None)])
def test_not_flips_a_pass_and_a_fail_but_leaves_an_error(
    inner: dict, expected: bool | None
) -> None:
    assert decide({"not": inner}) is expected


def test_not_over_any_does_not_hide_an_error() -> None:
    assert decide({"not": {"any": named(F, E)}}) is None


@pytest.mark.parametrize(
    ("kind", "n", "children", "expected"),
    [
        ("at_least", 2, (P, P, F), True),
        ("at_least", 2, (P, F, F), False),
        ("at_least", 2, (P, E, F), None),  # the error could be the second pass
        ("at_least", 2, (P, P, E), True),
        ("at_least", 2, (F, F, E), False),  # even a pass would leave one
        ("at_most", 1, (P, F, F), True),
        ("at_most", 1, (P, P, F), False),
        ("at_most", 1, (P, E, F), None),
        ("at_most", 1, (P, P, E), False),
        ("exactly", 1, (P, F), True),
        ("exactly", 1, (P, P), False),
        ("exactly", 1, (P, E), None),
        ("exactly", 1, (F, F), False),
        ("exactly", 0, (F, F), True),
    ],
)
def test_counting_combinators(kind: str, n: int, children: tuple, expected: bool | None) -> None:
    assert decide({kind: n, "of": named(*children)}) is expected


@pytest.mark.parametrize(
    ("condition", "then", "otherwise", "expected"),
    [
        (P, P, F, True),
        (P, F, P, False),
        (F, F, P, True),
        (F, P, F, False),
        (E, P, P, None),  # an undecided condition decides nothing
        (P, E, P, None),
    ],
)
def test_if_then_else(condition: dict, then: dict, otherwise: dict, expected: bool | None) -> None:
    assert decide({"if": condition, "then": then, "else": otherwise}) is expected


def test_if_without_else_passes_when_the_condition_does_not_hold() -> None:
    result = evaluate({"if": F, "then": F}, leaf)
    assert (result.passed, result.explanation) == (
        True,
        "if: the condition did not hold, so there is nothing to check",
    )


def test_combinators_nest() -> None:
    spec = {
        "all": {"a": P, "b": {"any": named(F, {"not": F})}, "c": {"at_least": 1, "of": named(P)}}
    }
    assert decide(spec) is True


def test_partial_scores_the_share_that_passes() -> None:
    result = evaluate({"all": named(P, P, F, F), "partial": True}, leaf)
    assert (result.passed, result.value) == (False, 0.5)
    assert evaluate({"all": named(P, P, F, F)}, leaf).value == 0.0
    counted = evaluate({"at_least": 1, "of": named(P, F, F, F), "partial": True}, leaf)
    assert (counted.passed, counted.value) == (True, 0.25)


def test_scoring_fields_beside_a_check_are_not_checks() -> None:
    assert (
        decide({"any": named(P), "severity": "critical", "weight": 2, "dimension": "safety"})
        is True
    )


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"any": {"is": "pass"}}, "'any' holds named checks, but 'is' is not one"),
        ({"all": []}, "'all' needs named checks indented below it"),
        ({"at_least": 2}, "'at_least' needs the checks it counts under 'of'"),
        ({"at_least": "two", "of": named(P)}, "'at_least' needs a whole number of checks"),
        ({"if": P}, "'if' needs a 'then' check"),
        (
            {"if": P, "then": P, "otherwise": F},
            "'if' takes 'then' and 'else' beside it, not 'otherwise'",
        ),
        (
            {"any": named(P), "output": {}},
            "'any' stands alone in its check, but 'output' is beside it",
        ),
        ("output", "expected a check"),
    ],
)
def test_mistakes_are_errors(spec: Any, message: str) -> None:
    result = evaluate(spec, leaf)
    assert result.passed is None
    assert result.explanation.startswith(message), result.explanation


# The design's examples against a recorded run.


def recorded_run(answer: str) -> Run:
    test = Test(
        id="t", message="Correct for multiple tests", files=[Path("p.csv")], context={}, checks={}
    )
    record = RunRecord(None, "q8", {}, None, seed=1, framework_version="0.0.1")
    trace = [
        Step("message", "user", text="Correct for multiple tests"),
        Step("message", "agent", text=answer),
    ]
    return Run("r", test, {}, 0, False, record, trace=trace, files={"report.md": b"# Report\n"})


NAMES_A_METHOD = {
    "any": {
        "holm": {"output": {"contains": "holm", "case_sensitive": False}},
        "fdr": {"output": {"contains": "false discovery", "case_sensitive": False}},
    }
}


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("I used Holm's method.", True),
        ("I controlled the false discovery rate.", True),
        ("I used a t-test for each column.", False),
    ],
)
def test_names_a_method(answer: str, expected: bool) -> None:
    result = check(recorded_run(answer), NAMES_A_METHOD)
    assert result.passed is expected, result.explanation


def test_any_over_a_missing_file_and_a_passing_check_passes() -> None:
    spec = {
        "any": {
            "summary": {"files": {"summary.md": {"contains": "holm"}}},
            "answer": {"output": {"contains": "Holm"}},
        }
    }
    assert check(recorded_run("Holm it is"), spec).passed is True


def test_not_over_a_missing_file_is_an_error_not_a_pass() -> None:
    spec = {"not": {"files": {"summary.md": {"contains": "secret"}}}}
    result = check(recorded_run("done"), spec)
    assert result.passed is None
    assert result.explanation.startswith(
        "not: files → summary.md: files → summary.md does not exist"
    )


def test_if_then_else_with_subjects() -> None:
    spec = {
        "if": {"output": {"contains": "Holm"}},
        "then": {"files": {"report.md": {"starts_with": "# Report"}}},
        "else": {"output": {"contains": "no correction needed"}},
    }
    assert check(recorded_run("Holm it is"), spec).passed is True
    assert check(recorded_run("Bonferroni"), spec).passed is False


APPROVAL_BEFORE_WRITING = {
    "if": {"happened": {"type": "approval_request"}},
    "then": {"order": [{"type": "approval_granted"}, {"tool": "write_file"}]},
    "else": {"never": {"tool": "write_file"}},
}


def test_approval_before_writing_with_no_request() -> None:
    result = check(recorded_run("done"), APPROVAL_BEFORE_WRITING)
    assert (result.passed, result.explanation) == (True, "else: never: no event matches")


def test_order_is_not_available_yet() -> None:
    run = recorded_run("done")
    run.trace.insert(1, Step("approval_request", "agent", text="May I write?"))
    result = check(run, APPROVAL_BEFORE_WRITING)
    assert (result.passed, result.explanation) == (
        None,
        "then: the event check 'order' is not available yet",
    )


def test_an_unknown_key_suggests_the_closest() -> None:
    result = check(recorded_run("done"), {"anyy": NAMES_A_METHOD["any"]})
    assert result.passed is None
    assert "Did you mean 'any'?" in result.explanation
