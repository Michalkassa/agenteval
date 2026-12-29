"""Statistics, checked against hand-computed values (design 10)."""

from __future__ import annotations

import pytest

from agenteval.metrics.stats import (
    StatsError,
    bootstrap_interval,
    cohen_kappa,
    holm,
    paired_test,
    pass_all_k,
    pass_at_k,
    wilson_interval,
)


@pytest.mark.parametrize(
    ("passes", "n", "expected"),
    [
        (8, 10, (0.4902, 0.9433)),  # by hand: centre 0.7166, spread 0.2266
        (0, 10, (0.0, 0.2775)),  # never 0..0, unlike the plain interval
        (10, 10, (0.7225, 1.0)),
        (50, 100, (0.4038, 0.5962)),
        (1.5, 2, (0.1979, 0.9733)),  # a win and a tie, which is half a win
    ],
)
def test_wilson(passes: float, n: int, expected: tuple[float, float]) -> None:
    assert wilson_interval(passes, n) == pytest.approx(expected, abs=1e-4)


@pytest.mark.parametrize(
    ("n", "c", "k", "at_k", "all_k"),
    [
        (5, 2, 1, 0.4, 0.4),  # k = 1: both are the pass rate
        (5, 2, 2, 0.7, 0.1),  # 1 - C(3,2)/C(5,2) = 1 - 3/10;  C(2,2)/C(5,2) = 1/10
        (5, 2, 4, 1.0, 0.0),  # 4 tries out of 5 must include a pass; can't all pass
        (10, 10, 3, 1.0, 1.0),
        (10, 0, 3, 0.0, 0.0),
    ],
)
def test_pass_at_k_and_pass_all_k(n: int, c: int, k: int, at_k: float, all_k: float) -> None:
    assert pass_at_k(n, c, k) == pytest.approx(at_k)
    assert pass_all_k(n, c, k) == pytest.approx(all_k)


def test_kappa() -> None:
    judge = [True, True, True, False, False, True, False, True, True, False]
    human = [True, True, False, False, False, True, False, True, True, True]
    # observed 0.8; chance 0.6*0.6 + 0.4*0.4 = 0.52; (0.8 - 0.52) / 0.48
    assert cohen_kappa(judge, human) == pytest.approx(0.5833, abs=1e-4)
    assert cohen_kappa(judge, judge) == 1.0
    assert cohen_kappa([True] * 4, [True] * 4) == 1.0
    assert cohen_kappa([True, False], [False, True]) == pytest.approx(-1.0)


def test_paired_test() -> None:
    a = [True] * 10 + [False] * 2
    b = [False] * 8 + [True] * 2 + [False, True]
    # they disagree 9 times: a alone passes 8, b alone 1; 2 * (C(9,0) + C(9,1)) / 2^9
    assert paired_test(a, b) == pytest.approx(20 / 512)
    assert paired_test(a, a) == 1.0
    assert paired_test([True, False], [False, True]) == 1.0


@pytest.mark.parametrize(
    ("p_values", "adjusted"),
    [
        ([], []),
        ([0.02], [0.02]),
        ([0.01, 0.04, 0.03], [0.03, 0.06, 0.06]),  # 0.04 * 1 is raised to 0.03 * 2
        ([0.6, 0.01, 0.5], [1.0, 0.03, 1.0]),  # 0.5 * 2, and 0.6 * 1 is raised to it
        ([0.7, 0.8], [1.0, 1.0]),  # 0.7 * 2 is capped
    ],
)
def test_holm_adjusts_p_values_in_the_order_given(
    p_values: list[float], adjusted: list[float]
) -> None:
    assert holm(p_values) == pytest.approx(adjusted)


def test_bootstrap_is_seeded_and_sensible() -> None:
    seconds = [1.0, 2.0, 3.0, 4.0, 10.0]
    low, high = bootstrap_interval(seconds, iterations=2000)
    assert low < sum(seconds) / 5 < high
    assert 1.0 <= low and high <= 10.0
    assert bootstrap_interval(seconds, iterations=2000) == (low, high)
    assert bootstrap_interval([3.0], iterations=100) == (3.0, 3.0)


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: wilson_interval(1, 0), "at least one run"),
        (lambda: wilson_interval(11, 10), "11 passes is not between 0 and 10"),
        (lambda: pass_at_k(5, 2, 6), r"k must be between 1 and the number of runs \(5\), not 6"),
        (lambda: cohen_kappa([True], []), "equally long"),
        (lambda: paired_test([True], []), "the same runs in both settings"),
        (lambda: bootstrap_interval([]), "at least one value"),
    ],
)
def test_impossible_inputs_say_why(call: object, message: str) -> None:
    with pytest.raises(StatsError, match=message):
        call()  # type: ignore[operator]
