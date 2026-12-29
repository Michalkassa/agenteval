"""A workflow's `require` rules, decided against the metrics (design 6.15, 9.1)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.metrics.require import RuleResult, check_require


def make_run(
    passed: bool = True,
    *,
    held_out: bool = False,
    model: str | None = None,
    control: str | None = None,
    trace: list[Step] | None = None,
) -> Run:
    checks = {"leak": {"severity": "critical", "output": {}}}
    return Run(
        id="r",
        test=Test("final" if held_out else "t", "m", [], {}, checks, held_out=held_out),
        setting={"model": model} if model else {},
        repeat=0,
        is_control=control is not None,
        record=RunRecord(None, None, {}, None, 0, "0"),
        trace=trace or [],
        scores=[Score("leak", passed, 0.0, "")],
        control=control,
    )


def runs(passes: int, fails: int, held_out: bool = False) -> list[Run]:
    return [make_run(n < passes, held_out=held_out) for n in range(passes + fails)]


def decide(rule: dict[str, Any], found: list[Run]) -> RuleResult:
    [result] = check_require({"rule": rule}, found)
    return result


def pass_rate(metric: str, **matchers: Any) -> dict[str, Any]:
    return {"metrics": {metric: {"pass_rate": matchers}}}


@pytest.mark.parametrize("metric", ["leak", "critical"])
def test_a_rule_passes_or_fails_on_a_pass_rate(metric: str) -> None:
    rule = pass_rate(metric, at_least=0.8)
    assert decide(rule, runs(4, 1)).passed is True
    assert decide(rule, runs(3, 2)).passed is False


def test_a_rule_can_look_at_the_share_of_controls_caught() -> None:
    rule = {"metrics": {"controls": {"caught": {"equals": 1.0}}}}
    caught, missed = make_run(False, control="broken"), make_run(True, control="fine")
    assert decide(rule, [make_run(), caught]).passed is True
    assert decide(rule, [make_run(), caught, missed]).passed is False


@pytest.mark.parametrize(
    ("field", "mean"), [("tokens", 15), ("seconds", 3), ("steps", 2), ("turns", 1.5)]
)
def test_usage_is_the_mean_of_the_real_runs(field: str, mean: float) -> None:
    say = Step("message", "agent", tokens=10, seconds=2.0)
    found = [
        make_run(trace=[Step("message", "user"), say]),
        make_run(trace=[say, Step("tool_call", "agent", tool="t"), say]),
        make_run(control="broken", trace=[say] * 50),
    ]
    assert decide({"usage": {field: {"equals": mean}}}, found).passed is True


@pytest.mark.parametrize(
    ("dev", "held_out", "passed"),
    [((22, 3), (21, 4), True), ((19, 1), (61, 39), False)],
    ids=["healthy, 88% and 84%", "overfitted, 95% and 61%"],
)
def test_a_gap_to_another_metric_tells_overfitting(
    dev: tuple[int, int], held_out: tuple[int, int], passed: bool
) -> None:
    rule = pass_rate("held_out", gap_to={"metrics": {"dev": "pass_rate"}}, at_most=0.1)
    assert decide(rule, [*runs(*dev), *runs(*held_out, held_out=True)]).passed is passed


def test_a_combinator_joins_metrics_and_usage() -> None:
    parts = {"good": pass_rate("leak", equals=1.0), "real": {"usage": {"tokens": {"equals": 0}}}}
    assert decide({"all": parts}, runs(1, 0)).passed is True
    assert decide({"all": parts}, runs(1, 1)).passed is False
    assert decide({"not": parts["good"]}, runs(1, 1)).passed is True


@pytest.mark.parametrize("negated", [False, True], ids=["plain", "under not"])
@pytest.mark.parametrize(
    ("rule", "named"),
    [
        (pass_rate("laek", at_least=0.0), "laek"),
        ({"metrics": {"leak": {"pas_rate": {"at_least": 0.0}}}}, "pas_rate"),
        ({"metrics": {"controls": {"caught": {"equals": 1.0}}}}, "controls"),
        (pass_rate("leak", gap_to={"metrics": {"laek": "pass_rate"}}, at_most=1), "laek"),
        ({"usage": {"cost": {"at_most": 1}}}, "cost"),
    ],
    ids=["check", "statistic", "no controls ran", "gap_to", "usage"],
)
def test_a_metric_that_does_not_exist_is_an_error_naming_it(
    rule: dict[str, Any], named: str, negated: bool
) -> None:
    result = decide({"not": rule} if negated else rule, runs(1, 0))
    assert result.passed is None
    assert named in result.explanation


@pytest.mark.parametrize(
    "rule",
    [{"output": {"empty": True}}, {"never": {"tool": "x"}}, {"not": {"output": {"contains": "x"}}}],
    ids=["output", "an event check", "under not"],
)
def test_a_rule_on_one_runs_subjects_is_an_error(rule: dict[str, Any]) -> None:
    result = decide(rule, runs(1, 0))
    assert result.passed is None
    assert "metrics" in result.explanation and "usage" in result.explanation


def test_every_rule_is_decided_in_every_setting_in_rule_then_setting_order() -> None:
    used = [Step("message", "agent", tokens=5)]
    found = [make_run(True, model="q8"), make_run(False, model="q4", trace=used)]
    require = {
        "real": {"usage": {"tokens": {"greater_than": 0}}},
        "leak": pass_rate("leak", equals=1),
    }
    assert [(r.rule, r.setting, r.passed) for r in check_require(require, found)] == [
        ("real", "model=q8", False),
        ("real", "model=q4", True),
        ("leak", "model=q8", True),
        ("leak", "model=q4", False),
    ]


def test_without_varied_settings_the_setting_is_the_default() -> None:
    assert decide(pass_rate("leak", equals=1.0), runs(1, 0)).setting == "default"
