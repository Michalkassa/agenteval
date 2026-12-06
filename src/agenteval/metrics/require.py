"""Check workflow `require` rules against metrics (design 4.2 step 8).

Supports `no_drop_vs: baseline/main` with `tolerance` (a number or `noise`) and `gap_to`.
"""

from __future__ import annotations

from typing import Any

from agenteval.core.types import Score
from agenteval.metrics.engine import Metrics


def check_require(require: dict[str, Any], metrics: Metrics,
                  baseline: Metrics | None = None) -> list[Score]:
    raise NotImplementedError
