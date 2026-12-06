"""Code judges registered for the `std` library (design 7).

LLM-judge words for the ten dimensions live in std/std.yaml; checks that have an
exact answer are implemented here as code judges.
"""

from __future__ import annotations

from agenteval.core.types import Run, Score
from agenteval.plugins.registry import register


@register("judge", "numbers_traceable")
class NumbersTraceable:
    """Every number in the final answer appears in some tool result."""

    def judge(self, run: Run) -> Score:
        raise NotImplementedError
