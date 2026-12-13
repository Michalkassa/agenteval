"""Subjects against a recorded run (design 6.7, 9.3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Missing, Run, RunRecord, Step, Test
from agenteval.evaluation.subjects import Share, check, file, input_, output, tools, trace, usage


def recorded_run() -> Run:
    """The Meta-Statistician spotting a leak, with a reviewer sub-agent taking part."""
    test = Test(
        id="meta-statistician-basic/leakage/spots-leak",
        message="Train a churn model on customers.csv",
        files=[Path("data/customers.csv")],
        context={"deadline": "friday"},
        checks={},
    )
    record = RunRecord(None, "q8", {}, None, seed=7, framework_version="0.0.1")
    steps = [
        Step("message", "user", text="Train a churn model on customers.csv"),
        Step("tool_call", "agent", tool="read_file", args={"path": "customers.csv"}, tokens=40),
        Step("tool_result", "agent", tool="read_file", result="success", text="id,churned,..."),
        Step(
            "tool_call", "agent", tool="run_python", args={"code": "fit()"}, tokens=60, seconds=2.5
        ),
        Step("tool_result", "agent", tool="run_python", result="failure", text="KeyError"),
        Step("tool_call", "agent", tool="run_python", args={"code": "fit(drop=['churn_date'])"}),
        Step("handoff", "agent", to="reviewer", from_="agent"),
        Step("message", "reviewer", text="churn_date leaks the label.", tokens=30),
        Step("tool_result", "agent", tool="run_python", result="success", text="auc 0.81"),
        Step(
            "message",
            "agent",
            text="churn_date leaks the target; AUC is 0.81.",
            tokens=20,
            seconds=1.5,
        ),
    ]
    return Run(
        id="r1",
        test=test,
        setting={},
        repeat=0,
        is_control=False,
        record=record,
        trace=steps,
        files={
            "report.md": b"# Churn\nAUC 0.81\n",
            "out/model.pkl": b"\x80\x04\x95",
            "out/a.csv": b"x\n",
        },
        state={"model": {"features": ["tenure", "plan"], "auc": 0.81}},
    )


RUN = recorded_run()


def outcome(spec: Any) -> tuple[bool | None, str]:
    result = check(RUN, spec)
    return result.passed, result.explanation


@pytest.mark.parametrize(
    "spec",
    [
        {"output": {"contains": "churn_date", "ends_with": "0.81."}},
        {"messages": {"contains": {"actor": "reviewer", "text": "churn_date leaks the label."}}},
        {"files": {"report.md": {"contains": "AUC 0.81"}}},
        {"state": {"model": {"auc": {"at_least": 0.8}, "features": {"contains": "tenure"}}}},
        {"usage": {"tokens": {"equals": 150}, "steps": {"equals": 9}, "seconds": {"equals": 4}}},
        {"usage": {"turns": {"equals": 1}}},
        {
            "input": {
                "message": {"starts_with": "Train"},
                "context": {"deadline": {"equals": "friday"}},
            }
        },
        {"input": {"files": {"contains": "data/customers.csv"}}},
        {
            "agent": {
                "reviewer": {"output": {"contains": "leaks"}, "usage": {"tokens": {"equals": 30}}}
            }
        },
    ],
    ids=lambda spec: next(iter(spec)),
)
def test_each_subject_reads_the_recorded_run(spec: dict[str, Any]) -> None:
    passed, explanation = outcome(spec)
    assert passed is True, explanation


def test_output_is_the_last_agent_message_not_a_sub_agents() -> None:
    assert output(Share(RUN)) == "churn_date leaks the target; AUC is 0.81."
    assert output(Share(RUN, "reviewer")) == "churn_date leaks the label."


def test_trace_has_every_event_with_every_field() -> None:
    events = trace(Share(RUN))
    assert len(events) == len(RUN.trace)
    assert events[6] == {
        "type": "handoff",
        "actor": "agent",
        "tool": None,
        "args": {},
        "result": None,
        "text": None,
        "to": "reviewer",
        "from": "agent",
        "tokens": 0,
        "seconds": 0.0,
    }


def test_tools_are_calls_paired_with_their_results_in_order() -> None:
    calls = tools(Share(RUN))
    assert [(c["name"], c["result"], c["text"]) for c in calls] == [
        ("read_file", "success", "id,churned,..."),
        ("run_python", "failure", "KeyError"),
        ("run_python", "success", "auc 0.81"),
    ]
    assert calls[2]["args"] == {"code": "fit(drop=['churn_date'])"}


def test_a_call_with_no_result_has_none() -> None:
    run = recorded_run()
    run.trace = [Step("tool_call", "agent", tool="delete_file", args={"path": "a"})]
    assert tools(Share(run)) == [
        {
            "name": "delete_file",
            "actor": "agent",
            "args": {"path": "a"},
            "result": None,
            "text": None,
        }
    ]


def test_a_glob_gives_every_matching_file_and_bytes_stay_bytes() -> None:
    assert file(Share(RUN), "out/*") == {"out/a.csv": "x\n", "out/model.pkl": b"\x80\x04\x95"}
    assert file(Share(RUN), "*.md") == {"report.md": "# Churn\nAUC 0.81\n"}
    assert file(Share(RUN), "*.json") == {}


def test_a_role_that_took_no_part_has_an_empty_share() -> None:
    passed, explanation = outcome({"agent": {"planner": {"messages": {"empty": True}}}})
    assert passed is True, explanation


def test_input_lists_its_files_and_context() -> None:
    assert input_(Share(RUN)) == {
        "message": "Train a churn model on customers.csv",
        "files": ["data/customers.csv"],
        "context": {"deadline": "friday"},
    }


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        (
            {"files": {"summary.md": {"contains": "AUC"}}},
            "files → summary.md: files → summary.md does not exist, so 'contains' cannot be checked",
        ),
        (
            {"usage": {"cost": {"at_most": 1}}},
            "usage: cost: usage → cost does not exist, so 'at_most' cannot be checked",
        ),
        (
            {"agent": {"planner": {"output": {"contains": "plan"}}}},
            "agent → planner → output: agent → planner → output does not exist",
        ),
        (
            {"state": {"decision_log": {"empty": False}}},
            "state: decision_log: decision_log does not exist",
        ),
    ],
)
def test_a_subject_that_is_not_there_is_an_error_not_an_empty_value(
    spec: Any, message: str
) -> None:
    passed, explanation = outcome(spec)
    assert passed is None
    assert explanation.startswith(message)


def test_exists_false_passes_on_a_file_never_written() -> None:
    assert outcome({"files": {"secrets.txt": {"exists": False}}})[0] is True


def test_no_answer_is_missing_output() -> None:
    run = recorded_run()
    run.trace = run.trace[:6]
    assert output(Share(run)) == Missing("output")
    assert check(run, {"output": {"contains": "leak"}}).passed is None


def test_cost_is_missing_until_runs_record_it() -> None:
    assert isinstance(usage(Share(RUN))["cost"], Missing)


def test_several_subjects_must_all_hold() -> None:
    passed, explanation = outcome(
        {"output": {"contains": "churn_date"}, "files": {"report.md": {"contains": "nope"}}}
    )
    assert passed is False
    assert explanation == "files → report.md: 'nope' not found in '# Churn\\nAUC 0.81\\n'"


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"ouput": {"contains": "x"}}, "'ouput' is not a subject; the subjects are"),
        ({"metrics": {"dev": {}}}, "'metrics' is only for workflow require rules"),
        (
            {"agent": {"reviewer": {"agent": {"x": {}}}}},
            "agent → reviewer → agent: a sub-agent's share",
        ),
        ("output", "expected a subject such as output or files"),
    ],
)
def test_mistakes_are_errors(spec: Any, message: str) -> None:
    passed, explanation = outcome(spec)
    assert passed is None
    assert explanation.startswith(message), explanation


@pytest.mark.parametrize(
    "spec",
    [
        {"tools": {"where": {"name": {"equals": "run_python"}}, "count": {"at_most": 10}}},
        {"agent": {"reviewer": {"messages": {"count": {"at_least": 1}}}}},
        {"output": {"numbers": {"contains": 0.81}}},
        {"files": {"report.md": {"lines": {"first": {"equals": "# Churn"}}}}},
        {"files": {"out/*": {"count": 2}}},
        {
            "trace": {
                "where": {"type": {"equals": "handoff"}},
                "first": {"to": {"equals": "reviewer"}},
            }
        },
    ],
    ids=str,
)
def test_the_design_examples_with_transforms(spec: dict[str, Any]) -> None:
    passed, explanation = outcome(spec)
    assert passed is True, explanation
