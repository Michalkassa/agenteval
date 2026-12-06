"""Coverage (design 9.4): per check, how often it passed, failed and errored across
real runs and controls; checks that never failed are flagged."""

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


def coverage(runs: list[Run]) -> list[CoverageRow]:
    raise NotImplementedError


def controls_caught(runs: list[Run]) -> float:
    """Share of control agents caught (design 9.2)."""
    raise NotImplementedError
