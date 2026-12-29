"""Statistics (design 10): Wilson intervals, bootstrap, pass@k, pass^k, Cohen's kappa,
paired comparisons.

Agents are not deterministic, so every rate comes with an interval, and two settings
are compared on the same tests and seeds. Everything here is plain Python and seeded,
so the same results always give the same numbers.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence


class StatsError(ValueError):
    """Numbers that a measure cannot be computed from, and why."""


def wilson_interval(passes: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """The Wilson score interval for a pass rate: sound even for 0 or n passes and small n.
    `passes` may hold halves, for ties."""
    if n <= 0:
        raise StatsError("a pass rate needs at least one run")
    if not 0 <= passes <= n:
        raise StatsError(f"{passes} passes is not between 0 and {n}")
    p = passes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - spread), min(1.0, centre + spread)


def bootstrap_interval(
    values: Sequence[float], *, iterations: int = 10_000, level: float = 0.95, seed: int = 0
) -> tuple[float, float]:
    """A percentile bootstrap interval for the mean of `values`, for measures that are not
    rates (cost, seconds, scores)."""
    if not values:
        raise StatsError("a bootstrap interval needs at least one value")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(iterations))
    tail = (1 - level) / 2
    low = means[math.floor(tail * (iterations - 1))]
    high = means[math.ceil((1 - tail) * (iterations - 1))]
    return low, high


def pass_at_k(n: int, c: int, k: int) -> float:
    """Probability of at least one pass in k tries, from n runs with c passes
    (the unbiased estimate: 1 - C(n-c, k) / C(n, k))."""
    _check_counts(n, c, k)
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_all_k(n: int, c: int, k: int) -> float:
    """pass^k: probability that all k tries pass (C(c, k) / C(n, k))."""
    _check_counts(n, c, k)
    return math.comb(c, k) / math.comb(n, k)


def cohen_kappa(a: Sequence[bool], b: Sequence[bool]) -> float:
    """Agreement between two raters (judge and human) beyond chance: 1 is full agreement,
    0 is what chance gives. When both always give the same single verdict, 1."""
    if len(a) != len(b) or not a:
        raise StatsError("kappa needs two equally long, non-empty lists of verdicts")
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    yes_a, yes_b = sum(a) / n, sum(b) / n
    chance = yes_a * yes_b + (1 - yes_a) * (1 - yes_b)
    if chance == 1:
        return 1.0
    return (observed - chance) / (1 - chance)


def paired_test(a: Sequence[bool], b: Sequence[bool]) -> float:
    """p-value for two settings compared on the same tests and seeds: the exact McNemar
    test on the pairs where they disagree. 1.0 when they never disagree."""
    if len(a) != len(b):
        raise StatsError("a paired comparison needs the same runs in both settings")
    only_a = sum(x and not y for x, y in zip(a, b, strict=True))
    only_b = sum(y and not x for x, y in zip(a, b, strict=True))
    n = only_a + only_b
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n
    return min(1.0, 2 * tail)


def holm(p_values: Sequence[float]) -> list[float]:
    """p-values adjusted for testing several things at once (Holm's method), in the order
    given: below 0.05 still means at most a 5% chance of any false finding among them."""
    n = len(p_values)
    adjusted = [0.0] * n
    highest = 0.0
    for rank, index in enumerate(sorted(range(n), key=lambda i: p_values[i])):
        highest = max(highest, min(1.0, p_values[index] * (n - rank)))
        adjusted[index] = highest
    return adjusted


def _check_counts(n: int, c: int, k: int) -> None:
    if not 0 <= c <= n:
        raise StatsError(f"{c} passes is not between 0 and {n}")
    if not 1 <= k <= n:
        raise StatsError(f"k must be between 1 and the number of runs ({n}), not {k}")
