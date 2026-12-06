"""Pick runs for blind human review (design 8).

Default: `sample: 0.1` spread across dimensions and settings, plus every run
listed in `always` (default `failed`; commonly also `critical`).
"""

from __future__ import annotations

from agenteval.core.types import Run
from agenteval.language.schema.common import Review


def sample_runs(runs: list[Run], settings: Review, seed: int = 0) -> list[Run]:
    raise NotImplementedError
