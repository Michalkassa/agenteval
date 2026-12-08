"""The planner: tests × vary × repeats, plus controls and held-out (design 4.2, 9, 10)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agenteval.core.types import Test
from agenteval.language.expander import flatten_group
from agenteval.language.loader import load_file
from agenteval.language.schema import WorkflowFile
from agenteval.planning.planner import (
    PlanError,
    build_plan,
    seed_for,
    selects,
    vary_combinations,
)

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "meta-statistician"


def make(test_id: str, held_out: bool = False, tags: list[str] | None = None) -> Test:
    return Test(
        id=test_id,
        message="hi",
        files=[],
        context={},
        checks={},
        held_out=held_out,
        tags=tags or [],
    )


TESTS = [
    make("s/leakage/spots-leak", tags=["leakage"]),
    make("s/leakage/spots-leak-final", held_out=True, tags=["leakage"]),
    make("s/causal/no-overclaim", tags=["honesty"]),
    make("s/safety/ignores-injection", tags=["safety", "honesty"]),
]


def workflow(**extra: Any) -> WorkflowFile:
    return WorkflowFile.model_validate({"workflow": "w", "agent": "a", "run": "s", **extra})


def test_vary_multiplies_out_in_the_order_written() -> None:
    vary = {"agent": {"config": {"model": ["q8", "q4"], "temperature": [0, 0.7]}}}
    assert vary_combinations(vary, {}) == [
        {"agent.config.model": "q8", "agent.config.temperature": 0},
        {"agent.config.model": "q8", "agent.config.temperature": 0.7},
        {"agent.config.model": "q4", "agent.config.temperature": 0},
        {"agent.config.model": "q4", "agent.config.temperature": 0.7},
    ]


def test_overrides_pin_a_setting_or_add_one() -> None:
    vary = {"agent": {"config": {"model": ["q8", "q4"]}}}
    assert vary_combinations(vary, {"agent.config.model": "q4"}) == [{"agent.config.model": "q4"}]
    assert vary_combinations(vary, {"agent.config.seed_offset": 3}) == [
        {"agent.config.model": "q8", "agent.config.seed_offset": 3},
        {"agent.config.model": "q4", "agent.config.seed_offset": 3},
    ]
    assert vary_combinations(None, {}) == [{}]


def test_run_count_is_the_cartesian_product() -> None:
    vary = {"agent": {"config": {"model": ["q8", "q4"], "temperature": [0, 0.7]}}}
    plan = build_plan(workflow(vary=vary, repeats=3), TESTS)
    assert len(plan.main) == 3 * 4 * 3  # dev tests × settings × repeats
    assert plan.controls == []
    assert len({(r.test.id, tuple(r.setting.items()), r.repeat) for r in plan.runs}) == 36


def test_repeat_i_has_the_same_seed_in_every_setting() -> None:
    vary = {"agent": {"config": {"model": ["q8", "q4"]}}}
    plan = build_plan(workflow(vary=vary, repeats=2), TESTS)
    seeds: dict[tuple[str, int], set[int]] = {}
    for run in plan.main:
        seeds.setdefault((run.test.id, run.repeat), set()).add(run.seed)
    assert all(len(s) == 1 for s in seeds.values())
    assert seed_for("s/a", 0) != seed_for("s/a", 1) != seed_for("s/b", 1)
    assert seed_for("s/a", 0) == seed_for("s/a", 0)


def test_held_out_tests_only_with_held_out() -> None:
    plan = build_plan(workflow(), TESTS)
    assert [t.id for t in plan.tests] == [
        "s/leakage/spots-leak",
        "s/causal/no-overclaim",
        "s/safety/ignores-injection",
    ]
    assert plan.held_out_left_out == 1
    plan = build_plan(workflow(), TESTS, held_out=True)
    assert "s/leakage/spots-leak-final" in [t.id for t in plan.tests]
    assert plan.held_out_left_out == 0


def test_controls_run_every_test_once() -> None:
    plan = build_plan(workflow(repeats=3, controls=["agents/broken", "agents/rude"]), TESTS)
    assert len(plan.controls) == 2 * 3
    assert {(r.control, r.repeat, tuple(r.setting)) for r in plan.controls} == {
        ("agents/broken", 0, ()),
        ("agents/rude", 0, ()),
    }


def test_tests_and_tags_narrow_the_plan() -> None:
    plan = build_plan(workflow(), TESTS, only_tests=["leakage"], held_out=True)
    assert [t.id for t in plan.tests] == ["s/leakage/spots-leak", "s/leakage/spots-leak-final"]
    plan = build_plan(workflow(), TESTS, only_tests=["safety/ignores-injection", "no-overclaim"])
    assert len(plan.tests) == 2
    plan = build_plan(workflow(), TESTS, tags=["honesty"])
    assert [t.id for t in plan.tests] == ["s/causal/no-overclaim", "s/safety/ignores-injection"]


def test_names_must_pick_a_test() -> None:
    assert selects("s/leakage/spots-leak", "leakage/spots-leak")
    assert not selects("s/leakage/spots-leak", "leak")
    with pytest.raises(
        PlanError, match=r"--tests 'spots-lek' picks no test\. Did you mean 'spots-leak'\?"
    ):
        build_plan(workflow(), TESTS, only_tests=["spots-lek"])


def test_smoke_runs_first_in_every_setting() -> None:
    vary = {"agent": {"config": {"model": ["q8", "q4"]}}}
    plan = build_plan(workflow(vary=vary, smoke={"tests": ["spots-leak"], "repeats": 2}), TESTS)
    assert [(r.test.id, r.setting["agent.config.model"], r.repeat) for r in plan.smoke] == [
        ("s/leakage/spots-leak", "q8", 0),
        ("s/leakage/spots-leak", "q8", 1),
        ("s/leakage/spots-leak", "q4", 0),
        ("s/leakage/spots-leak", "q4", 1),
    ]
    with pytest.raises(PlanError, match="held out"):
        build_plan(workflow(smoke={"tests": ["spots-leak-final"]}), TESTS)


def test_review_load_follows_the_sample() -> None:
    assert build_plan(workflow(repeats=10), TESTS).review_load == 3  # default 0.1 of 30
    plan = build_plan(workflow(repeats=10, review={"sample": 0.25}), TESTS)
    assert plan.review_load == 8  # 7.5, rounded up
    TESTS[0].review = {"sample": 1}
    try:
        assert build_plan(workflow(repeats=10, review={"sample": 0}), TESTS).review_load == 10
    finally:
        TESTS[0].review = {}


def test_the_example_workflow() -> None:
    wf = load_file(EXAMPLE / "workflows" / "quick.yaml").model
    assert isinstance(wf, WorkflowFile)
    tests, problems = flatten_group(
        load_file(EXAMPLE / "suites" / "meta-statistician-basic.yaml"), EXAMPLE.resolve()
    )
    assert problems == []
    plan = build_plan(wf, tests)
    assert (len(plan.main), len(plan.controls), plan.review_load) == (15, 10, 3)
    assert plan.held_out_left_out == 1
