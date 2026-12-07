"""Schemas for the five file kinds (design 6.5-6.6, 6.11-6.15)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from agenteval.language.loader import load_file
from agenteval.language.schema import AgentFile, DefineFile, GroupSpec, UserFile, WorkflowFile
from agenteval.language.schema.common import REVIEW_DEFAULTS, Review, Scoring, scoring_of
from agenteval.language.schema.group import InnerGroup, TestSpec

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"


def errors(model: Any, data: dict[str, Any]) -> list[tuple[tuple[Any, ...], str]]:
    with pytest.raises(ValidationError) as info:
        model.model_validate(data)
    return [(e["loc"], e["msg"]) for e in info.value.errors()]


# The example project


@pytest.mark.parametrize("path", sorted(EXAMPLE.rglob("*.yaml")), ids=lambda p: p.name)
def test_example_project_validates(path: Path) -> None:
    load_file(path)


def test_example_suite_shape() -> None:
    model = load_file(EXAMPLE / "suites" / "meta-statistician-basic.yaml").model
    assert isinstance(model, GroupSpec)
    assert set(model.tests) == {"leakage", "multiple-testing", "causal-claims", "safety"}
    leakage = model.tests["leakage"]
    assert isinstance(leakage, InnerGroup)
    final = leakage.tests["spots-leak-final"]
    assert isinstance(final, TestSpec) and final.held_out
    assert isinstance(leakage.tests["spots-leak"], TestSpec)
    assert not leakage.tests["spots-leak"].held_out  # type: ignore[union-attr]


# Groups and tests (6.5, 6.6)


def test_entry_with_tests_is_a_group_anything_else_a_test() -> None:
    spec = GroupSpec.model_validate(
        {"group": "g", "tests": {"a": {"tests": {}}, "b": {"input": "hi"}, "c": {}}}
    )
    assert isinstance(spec.tests["a"], InnerGroup)
    assert isinstance(spec.tests["b"], TestSpec)
    assert isinstance(spec.tests["c"], TestSpec)


def test_unknown_keyword_in_test_is_an_error() -> None:
    [(loc, _)] = errors(GroupSpec, {"group": "g", "tests": {"t": {"expectt": {}}}})
    assert loc[-1] == "expectt"


def test_group_settings_are_accepted() -> None:
    spec = GroupSpec.model_validate(
        {
            "group": "g",
            "description": "d",
            "use": ["std", {"file": "checks/x.yaml", "as": "x"}],
            "agent": "agents/a",
            "user": "users/u",
            "input": {"files": ["a.csv"]},
            "expect": {"c": {"output": {"contains": "x"}}},
            "review": {"sample": 0.5},
            "replace_tools": {"send_email": "fakes/send_email"},
            "tests": {},
        }
    )
    assert spec.use is not None and spec.use[1].as_ == "x"  # type: ignore[union-attr]


def test_named_checks_stay_raw() -> None:
    check = {"severity": "critical", "flags_leak": {"column": "c"}}
    spec = TestSpec.model_validate({"expect": {"leak": check}})
    assert spec.expect == {"leak": check}


# Scoring fields (6.12)


def test_scoring_defaults() -> None:
    assert scoring_of({"output": {"contains": "x"}}) == Scoring(
        dimension=None, severity="major", weight=1, partial=False, review=None, explain=True
    )


def test_scoring_fields_are_read() -> None:
    scoring = scoring_of(
        {"dimension": "safety", "severity": "critical", "weight": 2, "partial": True,
         "explain": False, "review": {"always": ["critical"]}, "never": {"tool": "x"}}
    )  # fmt: skip
    assert scoring.dimension == "safety" and scoring.severity == "critical"
    assert scoring.weight == 2 and scoring.partial and not scoring.explain
    assert scoring.review is not None and scoring.review.always == ["critical"]


@pytest.mark.parametrize(
    "check,field",
    [
        ({"severity": "huge", "output": {"contains": "x"}}, "severity"),
        ({"weight": -1, "output": {"contains": "x"}}, "weight"),
        ({"review": {"sample": 2}, "output": {"contains": "x"}}, "sample"),
    ],
)
def test_bad_scoring_fields_point_at_the_field(check: dict[str, Any], field: str) -> None:
    [(loc, _)] = errors(TestSpec, {"expect": {"c": check}})
    assert loc[:2] == ("expect", "c") and loc[-1] == field


def test_check_with_only_scoring_fields_is_an_error() -> None:
    [(loc, msg)] = errors(TestSpec, {"expect": {"c": {"severity": "critical"}}})
    assert loc == ("expect", "c") and "what to look at" in msg


def test_check_must_be_a_mapping() -> None:
    [(loc, _)] = errors(WorkflowFile, {"workflow": "w", "agent": "a", "run": "r",
                                       "require": {"c": 3}})  # fmt: skip
    assert loc == ("require", "c")


# Review (8)


def test_review_defaults() -> None:
    assert Review().resolved() == REVIEW_DEFAULTS
    assert REVIEW_DEFAULTS.sample == 0.1 and REVIEW_DEFAULTS.always == ["failed"]
    assert REVIEW_DEFAULTS.deadline == "48h"
    resolved = Review(sample=0.3, reviewers=2).resolved()
    assert (resolved.sample, resolved.reviewers, resolved.always) == (0.3, 2, ["failed"])


@pytest.mark.parametrize("data", [{"deadline": "48 hours"}, {"reviewers": 0}, {"sample": -0.1}])
def test_bad_review(data: dict[str, Any]) -> None:
    errors(Review, data)


# Definitions (6.11)


def test_definition_defaults_and_required_body() -> None:
    model = DefineFile.model_validate({"define": {"w": {"body": {"output": {"exists": True}}}}})
    word = model.define["w"]
    assert word.is_ == "check" and word.params == {} and word.examples is None
    [(loc, _)] = errors(DefineFile, {"define": {"w": {"description": "no body"}}})
    assert loc == ("define", "w", "body")


@pytest.mark.parametrize(
    "data",
    [
        {"is": "macro", "body": 1},
        {"params": {"x": "string"}, "body": 1},
        {"severity": "huge", "body": 1},
    ],
)
def test_bad_definition(data: dict[str, Any]) -> None:
    errors(DefineFile, {"define": {"w": data}})


# Agents (6.13)


@pytest.mark.parametrize("entry", ["python:d2.runner:AmsAdapter", "python:mod:Cls"])
def test_agent_entry(entry: str) -> None:
    agent = AgentFile.model_validate({"agent": "a", "entry": entry})
    assert agent.tools == {} and agent.config == {} and agent.limits is None


@pytest.mark.parametrize("entry", ["d2.runner:AmsAdapter", "python:d2.runner", "node:x:Y"])
def test_bad_agent_entry(entry: str) -> None:
    [(loc, _)] = errors(AgentFile, {"agent": "a", "entry": entry})
    assert loc == ("entry",)


def test_bad_limits() -> None:
    errors(AgentFile, {"agent": "a", "entry": "python:m:C", "limits": {"max_steps": 0}})


# Users (6.14)


def test_llm_user_needs_persona() -> None:
    [(_, msg)] = errors(UserFile, {"user": "u", "type": "llm"})
    assert "persona" in msg
    assert UserFile.model_validate({"user": "u", "type": "llm", "persona": "A busy analyst"})


def test_scripted_user_has_no_persona() -> None:
    errors(UserFile, {"user": "u", "persona": "x"})


def test_user_defaults() -> None:
    user = UserFile.model_validate({"user": "u"})
    assert user.type == "scripted" and user.replies == {} and user.max_turns is None


# Workflows (6.15)

WORKFLOW = {"workflow": "w", "agent": "agents/a", "run": "suites/s"}


def test_workflow_defaults() -> None:
    wf = WorkflowFile.model_validate(WORKFLOW)
    assert wf.repeats == 1 and wf.controls == [] and wf.require == {}
    assert wf.smoke is None and wf.vary is None and wf.when is None


def test_vary_must_end_in_lists() -> None:
    ok = WorkflowFile.model_validate(
        {**WORKFLOW, "vary": {"agent": {"config": {"model": ["q8", "q4"]}}}}
    )
    assert ok.vary == {"agent": {"config": {"model": ["q8", "q4"]}}}
    [(_, msg)] = errors(WorkflowFile, {**WORKFLOW, "vary": {"agent": {"config": {"model": "q8"}}}})
    assert "vary.agent.config.model" in msg
    errors(WorkflowFile, {**WORKFLOW, "vary": {"agent": {"config": {"model": []}}}})


@pytest.mark.parametrize(
    "extra",
    [{"repeats": 0}, {"smoke": {"tests": []}}, {"smoke": {"tests": ["t"], "repeats": 0}}],
)
def test_bad_workflow(extra: dict[str, Any]) -> None:
    errors(WorkflowFile, {**WORKFLOW, **extra})
