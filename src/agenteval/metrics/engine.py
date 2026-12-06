"""Aggregate scores per check, dimension, split and setting (design 4.1, 6.15).

Produces the tree behind the `metrics` subject:
    metrics -> <check> | <dimension> | critical | all | dev | held_out
            | controls -> caught | coverage -> never_failed
    each -> pass_rate, pass_at_1, pass_at_k, pass_all_k, mean,
            ci_lower, ci_upper, human_agreement (+ confirmed flag)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agenteval.core.types import Run
from agenteval.review.store import Verdict

AGREEMENT_THRESHOLD = 0.7  # design 8


@dataclass
class Metrics:
    by_setting: dict[str, dict[str, Any]] = field(default_factory=dict)

    def subject(self, setting: str | None = None) -> dict[str, Any]:
        """The `metrics` subject for `require` rules."""
        raise NotImplementedError


def compute(runs: list[Run], verdicts: list[Verdict]) -> Metrics:
    raise NotImplementedError
