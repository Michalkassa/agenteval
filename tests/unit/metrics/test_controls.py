"""Which control agents the checks caught (design 9.2)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.metrics.coverage import controls, controls_caught
from agenteval.metrics.engine import compute


def make_run(
    control: str | None, outcomes: dict[str, bool | None], setting: dict[str, Any] | None = None
) -> Run:
    return Run(
        id="r",
        test=Test("t", "m", [], {}, {name: {"output": {}} for name in outcomes}),
        setting=setting or {},
        repeat=0,
        is_control=control is not None,
        record=RunRecord(None, None, {}, None, 0, "0"),
        scores=[Score(name, passed, 0.0, "") for name, passed in outcomes.items()],
        control=control,
    )


REAL = make_run(None, {"leak": False, "polite": True})
RUNS = [
    REAL,
    make_run("agents/rude", {"leak": True, "polite": None}),
    make_run("agents/broken", {"cites": None, "leak": True, "polite": False}),
    make_run("agents/broken", {"leak": False, "polite": True, "short": True}),
]


def test_each_control_has_the_checks_that_failed_on_any_of_its_runs_and_the_others() -> None:
    assert [(c.control, c.failed, c.not_failed) for c in controls(RUNS)] == [
        ("agents/rude", [], ["leak", "polite"]),
        ("agents/broken", ["leak", "polite"], ["cites", "short"]),
    ]


def test_a_control_is_caught_when_a_check_failed_and_not_by_an_error() -> None:
    assert [c.caught for c in controls(RUNS)] == [False, True]


def test_controls_caught_is_the_share_of_control_agents_not_of_runs() -> None:
    assert controls_caught(RUNS) == 0.5


def test_without_control_runs_there_is_no_share() -> None:
    assert controls([REAL]) == []
    assert controls_caught([REAL]) is None


@pytest.mark.parametrize("setting", ["default", "model=q8"])
def test_the_metrics_subject_has_the_share_caught_in_every_setting(setting: str) -> None:
    metrics = compute([*RUNS, make_run(None, {"leak": True}, {"model": "q8"})])
    assert metrics.subject(setting)["controls"] == {"caught": 0.5}
    assert metrics.subject(setting)["leak"]["runs"] == 1  # control runs count nowhere else


def test_the_metrics_subject_has_no_controls_without_control_runs() -> None:
    assert "controls" not in compute([REAL]).subject()
