"""Two result sets compared on the same tests and repeats (design 10)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.core.types import Run, RunRecord, Score, Test
from agenteval.metrics.paired import Row, compare_runs
from agenteval.metrics.stats import StatsError


def make_run(
    outcomes: dict[str, bool | None],
    repeat: int = 0,
    *,
    test_id: str = "basic/leak",
    setting: dict[str, Any] | None = None,
    prefix: str = "",
    control: str | None = None,
    minor: tuple[str, ...] = (),
) -> Run:
    checks: dict[str, Any] = {
        name: {"output": {}, "severity": "minor" if name in minor else "major"} for name in outcomes
    }
    return Run(
        id=f"{prefix}{test_id}#{repeat}",
        test=Test(test_id, "m", [], {}, checks),
        setting=setting or {},
        repeat=repeat,
        is_control=control is not None,
        record=RunRecord(None, None, {}, None, 0, "0"),
        scores=[Score(name, passed, 0.0, "") for name, passed in outcomes.items()],
        control=control,
    )


def runs(**outcomes: list[bool]) -> list[Run]:
    """One run per repeat, from each check's outcomes: `runs(leak=[True, False])`."""
    repeats = zip(*outcomes.values(), strict=True)
    return [make_run(dict(zip(outcomes, row, strict=True)), n) for n, row in enumerate(repeats)]


def test_a_planted_difference_is_found_in_its_check_and_overall() -> None:
    a = runs(leak=[False] * 10, polite=[True] * 10)
    b = runs(leak=[True] * 10, polite=[True] * 10)
    result = compare_runs(a, b)
    assert (result.pairs, result.only_a, result.only_b) == (10, 0, 0)
    rows = [result.overall, *result.checks]
    assert [(r.name, r.pairs, r.a, r.b, r.verdict) for r in rows] == [
        ("every check", 10, 0.0, 1.0, "better"),
        ("leak", 10, 0.0, 1.0, "better"),
        ("polite", 10, 1.0, 1.0, "no clear difference"),
    ]
    assert compare_runs(b, a).checks[0].verdict == "worse"


def test_a_few_flips_both_ways_are_no_clear_difference() -> None:
    a = runs(leak=[True] * 3 + [False] * 2 + [True] * 5)
    b = runs(leak=[False] * 3 + [True] * 2 + [True] * 5)
    result = compare_runs(a, b)
    assert (result.checks[0].a, result.checks[0].b) == (0.8, 0.7)
    assert result.checks[0].verdict == result.overall.verdict == "no clear difference"


def test_p_values_are_adjusted_across_the_checks_but_not_overall() -> None:
    a = runs(leak=[False] * 6, polite=[True] * 6)
    b = runs(leak=[True] * 6, polite=[True] * 6)
    result = compare_runs(a, b)
    assert result.overall.p == pytest.approx(2 / 64)
    assert [row.p for row in result.checks] == pytest.approx([4 / 64, 1.0])


@pytest.mark.parametrize(
    ("p", "b", "verdict"),
    [
        (0.049, 0.6, "better"),
        (0.049, 0.4, "worse"),
        (0.05, 0.6, "no clear difference"),
        (0.01, 0.5, "no clear difference"),
    ],
)
def test_a_verdict_needs_p_below_0_05_and_a_change(p: float, b: float, verdict: str) -> None:
    assert Row(name="leak", pairs=10, a=0.5, b=b, p=p).verdict == verdict


def test_runs_are_paired_by_test_and_repeat_not_by_order() -> None:
    a = [make_run({"leak": True}, 0), make_run({"leak": False}, 1), make_run({"leak": True}, 2)]
    b = [
        make_run({"leak": False}, 0, test_id="basic/other"),
        make_run({"leak": False}, 1),
        make_run({"leak": True}, 0),
        make_run({"leak": False}, 3),
    ]
    result = compare_runs(a, b)
    assert (result.pairs, result.only_a, result.only_b) == (2, 1, 2)
    assert (result.overall.a, result.overall.b) == (0.5, 0.5)


def test_with_one_setting_on_each_side_the_setting_is_ignored() -> None:
    q8, q4 = {"model": "q8"}, {"model": "q4"}
    result = compare_runs(
        [make_run({"leak": True}, setting=q8)], [make_run({"leak": False}, setting=q4)]
    )
    assert (result.pairs, result.only_a, result.only_b) == (1, 0, 0)


def test_with_several_settings_on_a_side_runs_are_paired_by_setting() -> None:
    q8, q4 = {"model": "q8"}, {"model": "q4"}
    a = [make_run({"leak": True}, setting=q8), make_run({"leak": False}, setting=q4)]
    result = compare_runs(a, [make_run({"leak": True}, setting=q4)])
    assert (result.pairs, result.only_a, result.only_b) == (1, 1, 0)
    assert (result.overall.a, result.overall.b) == (0.0, 1.0)


def test_control_and_smoke_stage_runs_are_left_out() -> None:
    real = make_run({"leak": True}, test_id="smoke/answers")  # a suite called smoke
    left_out = [
        make_run({"leak": False}, 1, control="agents/broken"),
        make_run({"leak": False}, 2, prefix="smoke/"),
        make_run({"leak": False}, test_id="smoke/answers", prefix="smoke/"),
    ]
    result = compare_runs([real, *left_out], [*left_out[:1], real])
    assert (result.pairs, result.only_a, result.only_b) == (1, 0, 0)
    assert (result.overall.a, result.overall.b) == (1.0, 1.0)


def test_a_check_is_compared_only_where_both_runs_have_it() -> None:
    a = [make_run({"polite": True, "gone": True}, 0), make_run({"leak": True, "polite": False}, 1)]
    b = [make_run({"leak": True, "polite": True}, 0), make_run({"leak": False, "new": True}, 1)]
    rows = compare_runs(a, b).checks
    assert [(r.name, r.pairs, r.a, r.b) for r in rows] == [
        ("polite", 1, 1.0, 1.0),
        ("leak", 1, 1.0, 0.0),
    ]


def test_an_error_counts_as_not_passed() -> None:
    result = compare_runs([make_run({"leak": None})], [make_run({"leak": True})])
    assert [(r.pairs, r.a, r.b) for r in (result.overall, *result.checks)] == [(1, 0.0, 1.0)] * 2


def test_a_minor_check_does_not_decide_whether_the_run_passed() -> None:
    a = [make_run({"leak": True, "polite": False}, minor=("polite",))]
    result = compare_runs(a, a)
    assert (result.overall.a, result.checks[1].a) == (1.0, 0.0)


def test_without_pairs_it_says_so() -> None:
    with pytest.raises(StatsError, match="no test and repeat in both"):
        compare_runs([make_run({"leak": True}, 0)], [make_run({"leak": True}, 1)])
