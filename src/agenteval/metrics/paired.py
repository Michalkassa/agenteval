"""Two result sets compared on the same tests and repeats (design 10).

Repeat i of a test has the same seed everywhere, so runs are compared in pairs, which
shows a real change with fewer runs than two separate pass rates. Each check gets the
exact McNemar test, adjusted by Holm's method for the number of checks: without that,
twenty unchanged checks would give a "significant" one by chance.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace

from agenteval.core.types import Run, setting_name
from agenteval.evaluation.evaluator import Evaluator
from agenteval.metrics.stats import StatsError, holm, paired_test

SIGNIFICANT = 0.05
EVERY_CHECK = "every check"

Key = tuple[str, int, str]  # test id, repeat, setting


@dataclass(frozen=True)
class Row:
    """One check over the paired runs: its pass rate in each set, and the p-value."""

    name: str
    pairs: int
    a: float
    b: float
    p: float

    @property
    def verdict(self) -> str:
        if self.p >= SIGNIFICANT or self.a == self.b:
            return "no clear difference"
        return "better" if self.b > self.a else "worse"


@dataclass(frozen=True)
class Comparison:
    pairs: int
    only_a: int  # runs with no partner in b
    only_b: int
    overall: Row  # whether whole runs passed; its p-value is not adjusted
    checks: list[Row]  # p-values adjusted for the number of checks


@dataclass(frozen=True)
class Pairs:
    pairs: list[tuple[Run, Run]]
    only_a: int  # runs with no partner in b
    only_b: int


def pair_runs(a: list[Run], b: list[Run]) -> Pairs:
    """The runs of the same test, repeat and setting; the setting is ignored when each set
    has only one. Control and smoke runs are left out."""
    a, b = _compared(a), _compared(b)
    by_setting = any(len({setting_name(run.setting) for run in runs}) > 1 for runs in (a, b))
    in_a, in_b = _keyed(a, by_setting), _keyed(b, by_setting)
    pairs = [(run, in_b[key]) for key, run in in_a.items() if key in in_b]
    if not pairs:
        raise StatsError("there is no test and repeat in both result sets, so nothing to compare")
    return Pairs(pairs, len(in_a) - len(pairs), len(in_b) - len(pairs))


def compare_runs(a: list[Run], b: list[Run]) -> Comparison:
    """Compare b with a, over the paired runs. An error counts as not passed."""
    paired = pair_runs(a, b)
    pairs = paired.pairs
    outcomes: dict[str, list[tuple[bool, bool]]] = defaultdict(list)
    for before, after in pairs:
        scored = {score.check: score.passed is True for score in after.scores}
        for score in before.scores:
            if score.check in scored:
                outcomes[score.check].append((score.passed is True, scored[score.check]))
    rows = [_row(name, found) for name, found in outcomes.items()]
    adjusted = holm([row.p for row in rows])
    return Comparison(
        pairs=len(pairs),
        only_a=paired.only_a,
        only_b=paired.only_b,
        overall=_row(EVERY_CHECK, [(_passed(x), _passed(y)) for x, y in pairs]),
        checks=[replace(row, p=p) for row, p in zip(rows, adjusted, strict=True)],
    )


def _compared(runs: list[Run]) -> list[Run]:
    return [run for run in runs if not run.is_control and not run.is_smoke]


def _keyed(runs: list[Run], by_setting: bool) -> dict[Key, Run]:
    return {
        (run.test.id, run.repeat, setting_name(run.setting) if by_setting else ""): run
        for run in runs
    }


def _passed(run: Run) -> bool:
    return Evaluator().run_passed(run.scores, run.test.checks) is True


def _row(name: str, outcomes: list[tuple[bool, bool]]) -> Row:
    before, after = [x for x, _ in outcomes], [y for _, y in outcomes]
    n = len(outcomes)
    return Row(name, n, sum(before) / n, sum(after) / n, paired_test(before, after))
