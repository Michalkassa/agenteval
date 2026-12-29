"""Coverage (design 9.4): per check, how often it passed, failed and errored across
real runs and controls; checks that never failed are flagged. And which control agents
the checks caught (design 9.2)."""

from __future__ import annotations

from dataclasses import dataclass

from agenteval.core.types import Run


@dataclass
class CoverageRow:
    check: str
    passed: int
    failed: int
    errored: int
    control_failed: int

    @property
    def never_failed(self) -> bool:
        return self.failed == 0 and self.control_failed == 0


@dataclass(frozen=True)
class ControlResult:
    """What the checks made of one deliberately broken agent, over all its runs."""

    control: str
    failed: list[str]  # checks that failed on at least one run
    not_failed: list[str]  # the others: these cannot detect what is wrong with it

    @property
    def caught(self) -> bool:
        return bool(self.failed)


def coverage(runs: list[Run]) -> list[CoverageRow]:
    raise NotImplementedError


def controls(runs: list[Run]) -> list[ControlResult]:
    """One result per control agent. An error is not a failure, so it catches nothing."""
    failed: dict[str, dict[str, bool]] = {}
    for run in runs:
        if run.is_control:
            checks = failed.setdefault(run.control or "unnamed control", {})
            for score in run.scores:
                checks[score.check] = checks.get(score.check, False) or score.passed is False
    return [
        ControlResult(
            control,
            [check for check, did in checks.items() if did],
            [check for check, did in checks.items() if not did],
        )
        for control, checks in failed.items()
    ]


def controls_caught(runs: list[Run]) -> float | None:
    """Share of control agents caught; None when no control ran."""
    found = controls(runs)
    return sum(result.caught for result in found) / len(found) if found else None
