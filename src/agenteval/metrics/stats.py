"""Statistics (design 10): Wilson intervals, bootstrap, pass@k, pass^k, Cohen's kappa,
paired comparisons."""

from __future__ import annotations

from collections.abc import Sequence


def wilson_interval(passes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    raise NotImplementedError


def bootstrap_interval(values: Sequence[float], *, iterations: int = 10_000,
                       level: float = 0.95, seed: int = 0) -> tuple[float, float]:
    raise NotImplementedError


def pass_at_k(n: int, c: int, k: int) -> float:
    """Probability of at least one pass in k tries, from n runs with c passes."""
    raise NotImplementedError


def pass_all_k(n: int, c: int, k: int) -> float:
    """pass^k: probability that all k tries pass."""
    raise NotImplementedError


def cohen_kappa(a: Sequence[bool], b: Sequence[bool]) -> float:
    raise NotImplementedError


def paired_test(a: Sequence[bool], b: Sequence[bool]) -> float:
    """p-value for two settings compared on the same tests and seeds (e.g. McNemar)."""
    raise NotImplementedError
