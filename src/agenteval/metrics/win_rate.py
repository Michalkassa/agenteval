"""Which of two result sets gives the better answers, by a compare judge (design 6.16).

The judge sees both final answers to the same test and repeat, asked both ways round, so
two agents can be ranked by preference where both pass or both fail.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agenteval.core.types import Missing, Run
from agenteval.evaluation.subjects import Share, output
from agenteval.judges.service import JudgeService
from agenteval.metrics.paired import pair_runs
from agenteval.metrics.stats import wilson_interval

EVERY_TEST = "every test"
TIE = 0.5  # a compare judge's value: 0 worse, 0.5 tie, 1 better


@dataclass
class Tally:
    """How often the judge preferred the first set's answer."""

    name: str
    wins: int = 0
    ties: int = 0
    losses: int = 0
    errors: int = 0  # pairs with an answer missing, or that the judge could not decide

    @property
    def decided(self) -> int:
        return self.wins + self.ties + self.losses

    @property
    def rate(self) -> float | None:
        """The share of pairs the first set wins, a tie counting half."""
        return (self.wins + self.ties / 2) / self.decided if self.decided else None

    @property
    def interval(self) -> tuple[float, float] | None:
        if not self.decided:
            return None
        return wilson_interval(self.wins + self.ties / 2, self.decided)

    def add(self, value: float | None) -> None:
        if value is None:
            self.errors += 1
        elif value > TIE:
            self.wins += 1
        elif value < TIE:
            self.losses += 1
        else:
            self.ties += 1


@dataclass
class WinRate:
    overall: Tally
    tests: list[Tally] = field(default_factory=list)
    only_a: int = 0  # runs with no partner, which are not judged
    only_b: int = 0


def win_rate(a: list[Run], b: list[Run], judge: dict[str, Any], service: JudgeService) -> WinRate:
    """Ask `judge`, a compare judge, about every pair; its own `compare` is replaced by b's answer."""
    found = pair_runs(a, b)
    overall = Tally(EVERY_TEST)
    tests: dict[str, Tally] = {}
    for first, second in found.pairs:
        value = _preference(first, second, judge, service)
        overall.add(value)
        tests.setdefault(first.test.id, Tally(first.test.id)).add(value)
    return WinRate(overall, list(tests.values()), found.only_a, found.only_b)


def _preference(
    first: Run, second: Run, judge: dict[str, Any], service: JudgeService
) -> float | None:
    answers = output(Share(first)), output(Share(second))
    if any(isinstance(answer, Missing) for answer in answers):
        return None
    result, _ = service.judge(
        {**judge, "compare": answers[1]}, answers[0], first.test.message or ""
    )
    return None if result.passed is None else result.value
